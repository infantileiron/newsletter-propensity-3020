"""换版成效的纯计算：区内完读率、同印单整体完读率、换版增幅与退步区数。"""

from app.domain.contracts import REGIONS, REGION_LABELS, SIMPSON_HISTORY, TOTAL_CIRCULATION
from app.errors import BusinessError

RATE_SCALE = 100.0


def validate_order(order):
    try:
        north = int(order["north_copies"])
        south = int(order["south_copies"])
    except (KeyError, TypeError, ValueError) as error:
        raise BusinessError("印单份数必须是整数") from error
    if north < 0 or south < 0 or north + south != TOTAL_CIRCULATION:
        raise BusinessError(f"印单两区份数之和必须为 {TOTAL_CIRCULATION} 份")
    return {"north": north, "south": south}


def percent(completed, returned):
    """区内完读率（百分点），样本为空时不可计算。"""
    if returned == 0:
        return None
    return round(RATE_SCALE * completed / returned, 4)


def overall_percent(batch, copies):
    """按印单结构加权的整体完读率（百分点）。"""
    weighted = 0.0
    for region in REGIONS:
        returned = batch[region]["returned"]
        if returned == 0:
            raise BusinessError(f"{REGION_LABELS[region]}缺少已收回执，无法出数")
        weighted += batch[region]["completed"] * copies[region] / returned
    return round(RATE_SCALE * weighted / TOTAL_CIRCULATION, 4)


def region_brief(batch):
    return {
        region: {
            "completed": batch[region]["completed"],
            "returned": batch[region]["returned"],
            "completion_rate_pct": percent(batch[region]["completed"], batch[region]["returned"]),
        }
        for region in REGIONS
    }


def order_report(batches, order):
    """在同一张印单上比较新旧两版。

    增幅 = 新版按该印单加权的整体完读率 − 旧版按同一印单加权的整体完读率，
    单位为百分点。退步区数 = 新区内完读率严格低于旧版的发行区个数。
    所有读数来自同一批已收回执（由调用方在同一事务内抓取快照）。
    """
    copies = validate_order(order)
    old_rate, new_rate = (overall_percent(batches[edition], copies) for edition in ("old", "new"))
    regressing = []
    for region in REGIONS:
        old_region = percent(batches["old"][region]["completed"], batches["old"][region]["returned"])
        new_region = percent(batches["new"][region]["completed"], batches["new"][region]["returned"])
        if new_region < old_region:
            regressing.append(region)
    return {
        "order_id": order["order_id"],
        "copies": copies,
        "editions": {
            edition: {
                "regions": region_brief(batches[edition]),
                "overall_completion_pct": overall_percent(batches[edition], copies),
            }
            for edition in ("old", "new")
        },
        "uplift_pct_points": round(new_rate - old_rate, 4),
        "regressing_region_count": len(regressing),
        "regressing_regions": regressing,
    }


def simpson_demonstration():
    """复现主任看到的现象：区内率持平时，换印单结构会让整体率出现 0/18/36 的假增幅。"""
    history = SIMPSON_HISTORY
    rates = history["rates_per_hundred"]

    def aggregate(edition, north_copies):
        south_copies = TOTAL_CIRCULATION - north_copies
        weighted = (rates[edition]["north"] * north_copies
                    + rates[edition]["south"] * south_copies) / TOTAL_CIRCULATION
        return round(weighted, 4)

    cases = []
    old_distribution = history["old_distribution"]
    old_aggregate = aggregate("old", old_distribution["north"])
    for north_copies in history["new_north_copies"]:
        order = {"north": north_copies, "south": TOTAL_CIRCULATION - north_copies}
        new_aggregate = aggregate("new", north_copies)
        # 错误比较：新版整体率直接对旧版原始印单的整体率。
        apparent = round(new_aggregate - old_aggregate, 4)
        # 正确比较：旧版也按这张印单重新加权，区内率持平时增幅恒为零。
        like_for_like = round(new_aggregate - aggregate("old", north_copies), 4)
        cases.append({"new_order": order, "apparent_uplift_pct_points": apparent,
                      "like_for_like_uplift_pct_points": like_for_like})
    return {
        "old_order": old_distribution,
        "old_overall_completion_pct": old_aggregate,
        "per_hundred_reads": rates,
        "cases": cases,
        "explanation": "两地完读率与旧版持平时，拿同一张印单比较新旧两版，三次换版增幅都应为零；"
                       "非零数字来自把新版整体率与旧版另一张印单的整体率直接相减。",
    }
