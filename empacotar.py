"""Gera o Controle Financeiro para distribuir.

Windows:  py -3.13 empacotar.py   ->  executável, .zip portátil e (se houver Inno Setup) instalador
Mac:      python3 empacotar.py    ->  Controle Financeiro.app dentro de um .dmg

O executável é sempre do sistema onde o script roda: o .dmg só pode ser gerado num Mac
(ou no GitHub Actions, veja .github/workflows/mac.yml).

Resultado em ``dist/``. Nenhum dado pessoal vai junto: a pasta ``Data`` nunca é incluída.
Requer:  pip install pyinstaller  (no Mac, também: pip install pillow)
Instalador (opcional):  Inno Setup 6, https://jrsoftware.org/isinfo.php
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

from financeiro import __autor__, __version__  # noqa: E402

NOME = "Controle Financeiro"
BUILD = RAIZ / "build"
DIST = RAIZ / "dist"
PASTA_APP = DIST / NOME
MAC = sys.platform == "darwin"


def gerar_icone() -> Path:
    """O mesmo ícone desenhado pelo aplicativo: .ico no Windows; .png no Mac (o PyInstaller converte com o Pillow)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5.QtCore import QSize
    from PyQt5.QtWidgets import QApplication
    from financeiro.ui.janela import icone_aplicativo
    _app = QApplication.instance() or QApplication([])
    destino = BUILD / ("icone.png" if MAC else "icone.ico")
    destino.parent.mkdir(parents=True, exist_ok=True)
    lado = 1024 if MAC else 256
    if not icone_aplicativo().pixmap(QSize(lado, lado)).save(str(destino), "PNG" if MAC else "ICO"):
        raise SystemExit("Não foi possível gerar o ícone.")
    return destino


def gerar_versao() -> Path:
    """Propriedades do .exe (botão direito > Propriedades > Detalhes)."""
    numeros = tuple(int(n) for n in __version__.split(".")) + (0,)
    texto = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numeros}, prodvers={numeros}),
  kids=[
    StringFileInfo([StringTable('041604B0', [
      StringStruct('CompanyName', '{__autor__}'),
      StringStruct('FileDescription', '{NOME}'),
      StringStruct('FileVersion', '{__version__}'),
      StringStruct('ProductName', '{NOME}'),
      StringStruct('ProductVersion', '{__version__}'),
      StringStruct('LegalCopyright', '© {__autor__}'),
      StringStruct('OriginalFilename', '{NOME}.exe')])]),
    VarFileInfo([VarStruct('Translation', [0x0416, 1200])])
  ]
)
"""
    destino = BUILD / "versao.txt"
    destino.write_text(texto, encoding="utf-8")
    return destino


def gerar_executavel(icone: Path, versao: Path | None) -> None:
    proprio_do_sistema = (["--osx-bundle-identifier", "br.silvara.controlefinanceiro"] if MAC
                          else ["--version-file", str(versao)])
    comando = [
        sys.executable, "-m", "PyInstaller", str(RAIZ / "interface.py"),
        "--name", NOME, "--windowed", "--onedir", "--noconfirm", "--clean",
        "--icon", str(icone), *proprio_do_sistema,
        "--distpath", str(DIST), "--workpath", str(BUILD / "pyinstaller"), "--specpath", str(BUILD),
        "--hidden-import", "openpyxl", "--hidden-import", "pypdf",
        # Bibliotecas grandes que o app não usa: deixam o pacote menor.
        *[a for m in ("tkinter", "matplotlib", "scipy", "IPython", "notebook", "pytest", "PyQt5.QtWebEngineWidgets",
                      "PyQt5.QtQml", "PyQt5.QtQuick", "PyQt5.QtMultimedia", "PyQt5.QtBluetooth") for a in ("--exclude-module", m)],
    ]
    subprocess.run(comando, check=True, cwd=RAIZ)
    if MAC:
        ajustar_info_plist()
    else:
        shutil.copy2(RAIZ / "README.md", PASTA_APP / "LEIA-ME.txt")


def ajustar_info_plist() -> None:
    """Versão, autoria, categoria e tela Retina no .app."""
    import plistlib
    caminho = DIST / f"{NOME}.app" / "Contents" / "Info.plist"
    with open(caminho, "rb") as f:
        info = plistlib.load(f)
    info.update({"CFBundleShortVersionString": __version__, "CFBundleVersion": __version__,
                 "NSHumanReadableCopyright": f"© {__autor__}", "NSHighResolutionCapable": True,
                 "LSApplicationCategoryType": "public.app-category.finance"})
    with open(caminho, "wb") as f:
        plistlib.dump(info, f)


def gerar_dmg() -> Path:
    """Imagem de disco com o app, o atalho para Aplicativos e o leia-me: o jeito comum de distribuir no Mac."""
    arquitetura = "AppleSilicon" if platform.machine() == "arm64" else "Intel"
    palco = BUILD / "dmg"
    if palco.exists():
        shutil.rmtree(palco)
    palco.mkdir(parents=True)
    # ditto preserva os atributos e links internos do .app (cp comum pode corrompê-lo).
    subprocess.run(["ditto", str(DIST / f"{NOME}.app"), str(palco / f"{NOME}.app")], check=True)
    (palco / "Aplicativos").symlink_to("/Applications")
    shutil.copy2(RAIZ / "README.md", palco / "LEIA-ME.txt")
    destino = DIST / f"ControleFinanceiro-{__version__}-Mac-{arquitetura}.dmg"
    destino.unlink(missing_ok=True)
    subprocess.run(["hdiutil", "create", "-volname", NOME, "-srcfolder", str(palco), "-ov", "-format", "UDZO", str(destino)],
                   check=True)
    return destino


def gerar_zip() -> Path:
    base = DIST / f"ControleFinanceiro-{__version__}-portatil"
    return Path(shutil.make_archive(str(base), "zip", DIST, NOME))


def gerar_instalador() -> Path | None:
    candidatos = [shutil.which("ISCC"), r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe",
                  str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe")]
    iscc = next((c for c in candidatos if c and Path(c).exists()), None)
    if not iscc:
        print("Inno Setup não encontrado: instalador não gerado (o .zip portátil já basta para compartilhar).")
        return None
    subprocess.run([iscc, f"/DVersao={__version__}", f"/DAutor={__autor__}", f"/DRaiz={RAIZ}", str(RAIZ / "instalador.iss")],
                   check=True, cwd=RAIZ)
    return DIST / f"ControleFinanceiro-{__version__}-instalador.exe"


def main() -> None:
    for antigo in (PASTA_APP, DIST / f"{NOME}.app"):
        if antigo.exists():
            shutil.rmtree(antigo)
    icone = gerar_icone()
    gerar_executavel(icone, None if MAC else gerar_versao())
    assert not (PASTA_APP / "Data").exists(), "A pasta Data não pode ir no pacote."
    if MAC:
        print(f"\nApp: {DIST / (NOME + '.app')}")
        print(f"DMG: {gerar_dmg()}")
        return
    print(f"\nExecutável: {PASTA_APP / (NOME + '.exe')}")
    print(f"Portátil:   {gerar_zip()}")
    instalador = gerar_instalador()
    if instalador:
        print(f"Instalador: {instalador}")


if __name__ == "__main__":
    main()
