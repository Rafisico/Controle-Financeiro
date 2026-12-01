@echo off
rem Abre o Controle Financeiro sem deixar uma janela de terminal aberta.
cd /d "%~dp0"
start "" pyw -3.13 interface.py
