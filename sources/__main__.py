"""允许 ``python -m sources ...`` 调用真实数据 CLI。"""

from .cli import main


if __name__ == "__main__":
    raise SystemExit(main())
