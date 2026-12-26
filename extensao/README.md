# Extensão Bilateral Ultra — Porta ChatGPT (Edge MV3)

Extensão Manifest V3 para Microsoft Edge que observa o DOM de `https://chatgpt.com/*`, detecta unidades Bilateral Ultra após estabilização do streaming e entrega ao daemon local via Native Messaging.

## 1. Carregar a Extensão no Edge (Modo Desenvolvedor)

1. Abra `edge://extensions` no Microsoft Edge.
2. Ative **Modo de desenvolvedor** (canto inferior esquerdo).
3. Clique em **Carregar sem pacote** e selecione a pasta `extensao/` **de dentro deste repositório** (o `host.py` resolve a raiz do repo por `parents[2]` e importa `src/`).
4. Copie o **ID da extensão** gerado pelo Edge.

## 2. Registrar o Native Messaging Host no Windows

1. Edite `extensao/native-host/com.bilateral_ultra.host.json` (sem commitar IDs ou caminhos locais):
   - Ajuste `"path"` para o caminho absoluto de `extensao\native-host\run_host.bat` no Windows.
   - Substitua `SUBSTITUA_PELO_ID_DA_EXTENSAO_NO_EDGE` pelo ID copiado no passo 1.
2. **Obrigatório (fail-closed):** Defina `set BILATERAL_ALLOWED_EXTENSION_IDS=<ID_DA_EXTENSAO>` diretamente em `extensao/native-host/run_host.bat` (caminho primário, pois `setx` não propaga para o processo já aberto do Edge). A prova primária de origem no Edge é `allowed_origins` no manifesto do host; `BILATERAL_ALLOWED_EXTENSION_IDS` atua como segunda barreira obrigatória no processo Python.
3. Registre a chave no Registro do Windows (PowerShell):

```powershell
New-Item -Path "HKCU:\Software\Microsoft\Edge\NativeMessagingHosts\com.bilateral_ultra.host" -Force | Out-Null
Set-ItemProperty -Path "HKCU:\Software\Microsoft\Edge\NativeMessagingHosts\com.bilateral_ultra.host" -Name "(Default)" -Value "C:\caminho\para\muse-tester\extensao\native-host\com.bilateral_ultra.host.json"
```

## 3. Testar com Unidade Falsa

1. Abra `https://chatgpt.com/` no Edge e verifique o selo no canto inferior direito: `Bilateral Ultra: observando`.
2. Teste o host diretamente via Python (sem navegador) usando `tests/test_native_host.py`:

```bash
PYTHONPATH=src pytest -v tests/test_native_host.py
```
