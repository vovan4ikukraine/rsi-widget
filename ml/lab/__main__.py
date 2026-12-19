from __future__ import annotations

import uvicorn

from ml import config
from ml.lab.api import create_app
from ml.lab.auth import load_token
from ml.lab.service import LabService
from ml.lab.store import LabelStore


def main() -> None:
    token_path = config.DATA_DIR / "lab_token"
    token = load_token(token_path)
    store = LabelStore(config.DATA_DIR / "labels.sqlite")
    service = LabService(store)
    app = create_app(service, token)
    print("Historical Pattern Lab: http://127.0.0.1:8765")
    print(f"Пароль: {token}")
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="info")


if __name__ == "__main__":
    main()
