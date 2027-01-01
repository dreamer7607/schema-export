@echo off
pip install pyodbc pymysql openpyxl pyinstaller
pyinstaller --onefile --console schema_export.py
pause
