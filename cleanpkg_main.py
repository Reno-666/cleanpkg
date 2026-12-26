#!/usr/bin/env python3
"""Điểm khởi chạy CleanPkg (dùng cho cả chế độ nguồn và AppImage/PyInstaller)."""

from cleanpkg.app import main

if __name__ == "__main__":
    raise SystemExit(main())
