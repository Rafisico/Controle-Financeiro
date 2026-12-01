; Instalador do Controle Financeiro (Inno Setup 6). Gerado por: py -3.13 empacotar.py
; Instala só para o usuário atual: não pede senha de administrador.
; Os dados ficam em Documentos\Controle Financeiro e NÃO são apagados ao desinstalar.

#ifndef Versao
  #define Versao "2.0.0"
#endif
#ifndef Autor
  #define Autor "Rafael Aparecido da Silva"
#endif
#ifndef Raiz
  #define Raiz "."
#endif

[Setup]
AppId={{6F2B8C1E-3A54-4D7B-9E21-C0F1A5D7B834}
AppName=Controle Financeiro
AppVersion={#Versao}
AppPublisher={#Autor}
AppCopyright=© {#Autor}
DefaultDirName={localappdata}\Programs\Controle Financeiro
DefaultGroupName=Controle Financeiro
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#Raiz}\dist
OutputBaseFilename=ControleFinanceiro-{#Versao}-instalador
SetupIconFile={#Raiz}\build\icone.ico
UninstallDisplayIcon={app}\Controle Financeiro.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "{#Raiz}\dist\Controle Financeiro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Controle Financeiro"; Filename: "{app}\Controle Financeiro.exe"
Name: "{group}\Leia-me"; Filename: "{app}\LEIA-ME.txt"
Name: "{autodesktop}\Controle Financeiro"; Filename: "{app}\Controle Financeiro.exe"; Tasks: atalho

[Run]
Filename: "{app}\Controle Financeiro.exe"; Description: "Abrir o Controle Financeiro agora"; Flags: nowait postinstall skipifsilent
