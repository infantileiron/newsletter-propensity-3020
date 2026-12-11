"""街线短报换版成效领域约定与演示数据。"""

EDITIONS = ("old", "new")
EDITION_LABELS = {"old": "旧版", "new": "新版"}
REGIONS = ("north", "south")
REGION_LABELS = {"north": "北区", "south": "南区"}
TOTAL_CIRCULATION = 1000

# 试读记录按旧版实际印单（北区 200、南区 800）各留 1000 份回执，
# 各发行区完读率与题目给定的「每百份完读数」完全一致。
SEED_DISTRIBUTION = {"north": 200, "south": 800}
SEED_COMPLETION = {
    "old": {"north": 80, "south": 20},   # 旧版：北区 80/百，南区 20/百
    "new": {"north": 85, "south": 15},   # 新版：北区 85/百，南区 15/百
}
# 入账期间迟到的旧版南区回执：原先没记完读，因此 completed=0。
LATE_RECEIPT = {
    "receipt_id": "OLD-SOUTH-LATE-0001",
    "edition": "old",
    "region": "south",
    "completed": 0,
    "source": "manual-late",
    "note": "旧版南区迟到回执，原先未记完读",
}

# 下周只有两张备选印单，每张 1000 份；余下 200 份送另一区。
CANDIDATE_ORDERS = [
    {"order_id": "renewal-first", "north_copies": 200, "south_copies": 800,
     "note": "南区常订户续读优先，预留南区 800 份，余下 200 份给北区书展"},
    {"order_id": "bookfair-first", "north_copies": 800, "south_copies": 200,
     "note": "北区书展优先，预留北区 800 份派发位，余下 200 份给南区续读"},
]

# 主任最初观察到的换版成效（两地完读率与旧版持平时的历史印单）。
SIMPSON_HISTORY = {
    "rates_per_hundred": {"old": {"north": 80, "south": 20},
                          "new": {"north": 80, "south": 20}},
    "old_distribution": {"north": 200, "south": 800},
    "new_north_copies": (200, 500, 800),
}

PROFILE = {
    "title": "街线短报·试读版换版成效",
    "summary": "按同一张印单比较新旧两版的发行区完读率，避免因北区/南区结构不同产生的辛普森式误读。",
    "object": "新旧两版各 1000 份试读回执与下周 1000 份备选印单",
    "outcome": "本次采用印单的换版增幅（百分点）与退步区数（完读率低于旧版的发行区个数）",
    "editions": {edition: EDITION_LABELS[edition] for edition in EDITIONS},
    "regions": {region: REGION_LABELS[region] for region in REGIONS},
    "total_circulation": TOTAL_CIRCULATION,
    "workflow": [
        "旧版北区 200 份、南区 800 份，每区一栏；新版同样发 1000 份。",
        "同一印单结构下比较两版，区内完读率持平时换版增幅必须为零。",
        "下周在续读优先（南 800）与书展优先（北 800）两张印单之间采用一张。",
        "入账期间旧版南区迟到回执补记，重放不重复计入。",
        "重启服务后仍可按原版次（旧版）查到这次补记。",
    ],
}
