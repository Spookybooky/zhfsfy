import os

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_ID = int(os.getenv("API_ID", 0))
API_HASH = os.getenv("API_HASH")
PHONE = os.getenv("PHONE")

ACCOUNTS = {
    "acc_1": {
        "API_ID": int(os.getenv("ACC_1_API_ID", 0)),
        "API_HASH": os.getenv("ACC_1_API_HASH"),
        "PHONE": os.getenv("ACC_1_PHONE")
    },
    "acc_2": {
        "API_ID": int(os.getenv("ACC_2_API_ID", 0)),
        "API_HASH": os.getenv("ACC_2_API_HASH"),
        "PHONE": os.getenv("ACC_2_PHONE")
    },
    "acc_3": {
        "API_ID": int(os.getenv("ACC_3_API_ID", 0)),
        "API_HASH": os.getenv("ACC_3_API_HASH"),
        "PHONE": os.getenv("ACC_3_PHONE")
    },
    "acc_4": {
        "API_ID": int(os.getenv("ACC_4_API_ID", 0)),
        "API_HASH": os.getenv("ACC_4_API_HASH"),
        "PHONE": os.getenv("ACC_4_PHONE")
    }
} 
