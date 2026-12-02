@echo off
setlocal
cd /d "%~dp0"
title Final Expense Chatbot
start "" ".\.venv\Scripts\pythonw.exe" -X utf8 final_expense_window.py
