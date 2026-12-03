from pathlib import Path
CANDIDATE_COUNT = 25
MAX_ATTEMPTS = 250
CGP_MIN_GROUPS = 4
CGP_MAX_GROUPS = 18
OPTIMIZE_LAYOUT = True
HC_STEPS = 100
HC_NEIGHBORS = 25
HC_BELT_BRIDGE = True
HC_REQUIRE_GAP = False  # HC: допускаем соприкосновение корпусов, но не наложение  # разрешать новые прямые перпендикулярные пересечения только в HC
SA_BELT_BRIDGE = True   # разрешать новые Belt Bridge в SA
SA_REQUIRE_GAP = False  # SA: запрет наложения корпусов без обязательного зазора
SA_STEPS = 7000         # верхний предел
SA_T_START = 100
SA_T_END = 0.1
SA_COOLING = 0.97
SA_PER_TEMP = 50
leaf_share = 1
MINUTES = None
W, H = 70, 70
SEED = None  # None — новый seed при каждом запуске; целое число — воспроизводимый запуск
BELT_RATE = 30  # модельная пропускная способность, ед./мин
LOGISTICS_RATE = 30  # для одного разгрузчика или приёмника, ед./мин
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Типы модулей из таблицы 4 и уточнённый архитектором порядок 29 связей.
ML_MODULE_TYPES = (
    "Depot Unloader", "Filling Unit", "Fitting Unit", "Gearing Unit",
    "Grinding Unit", "Moulding Unit", "Packaging Unit", "Planting Unit",
    "Protocol Stash", "Refining Unit", "Seed-Picking Unit", "Shredding Unit",
)
ML_CONNECTION_TYPES = (
    ("Depot Unloader", "Refining Unit"),
    ("Depot Unloader", "Seed-Picking Unit"),
    ("Depot Unloader", "Shredding Unit"),
    ("Filling Unit", "Protocol Stash"),
    ("Fitting Unit", "Packaging Unit"),
    ("Fitting Unit", "Protocol Stash"),
    ("Gearing Unit", "Protocol Stash"),
    ("Grinding Unit", "Packaging Unit"),
    ("Grinding Unit", "Refining Unit"),
    ("Grinding Unit", "Filling Unit"),
    ("Grinding Unit", "Protocol Stash"),
    ("Moulding Unit", "Filling Unit"),
    ("Moulding Unit", "Protocol Stash"),
    ("Packaging Unit", "Protocol Stash"),
    ("Planting Unit", "Shredding Unit"),
    ("Planting Unit", "Refining Unit"),
    ("Planting Unit", "Seed-Picking Unit"),
    ("Planting Unit", "Protocol Stash"),
    ("Refining Unit", "Gearing Unit"),
    ("Refining Unit", "Shredding Unit"),
    ("Refining Unit", "Moulding Unit"),
    ("Refining Unit", "Fitting Unit"),
    ("Refining Unit", "Protocol Stash"),
    ("Seed-Picking Unit", "Planting Unit"),
    ("Seed-Picking Unit", "Protocol Stash"),
    ("Shredding Unit", "Grinding Unit"),
    ("Shredding Unit", "Filling Unit"),
    ("Shredding Unit", "Packaging Unit"),
    ("Shredding Unit", "Protocol Stash"),
)

ML_FEATURE_COLUMNS = (
    "Target_quantity", "Target_name",
    *(unit.replace(" ", "_") for unit in ML_MODULE_TYPES),
    *(f"{source}_to_{target}".replace(" ", "_")
      for source, target in ML_CONNECTION_TYPES),
    "Density", "NVoAD", "Max_Distance", "NVoBBA",
)
ML_DATASET_COLUMNS = ("Number", *ML_FEATURE_COLUMNS, "Score")

