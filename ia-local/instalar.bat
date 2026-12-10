@echo off
rem Instalador da IA local do Nexus (10/12/2026). Roda sem administrador, tudo na pasta do usuario:
rem Ollama (IA local), Node portatil, o repositorio Engfy so com os textos dos livros, o modelo de IA e a tarefa da noite.
setlocal
set BASE=%LOCALAPPDATA%\NexusIA
set OLL=%LOCALAPPDATA%\Programs\Ollama
mkdir "%BASE%" 2>nul
cd /d "%BASE%"
echo inicio %date% %time% > "%BASE%\instalar-log.txt"
echo.
echo ===== IA local do Nexus: instalando (pode levar uns 20 minutos) =====
echo.
if not exist "%OLL%\ollama.exe" (
  echo [1/5] Baixando o Ollama...
  curl -L --fail -o OllamaSetup.exe https://ollama.com/download/OllamaSetup.exe || goto erro
  echo       Instalando o Ollama...
  OllamaSetup.exe /VERYSILENT /NORESTART /SUPPRESSMSGBOXES
) else echo [1/5] Ollama ja instalado.
if not exist "%BASE%\node\node.exe" (
  echo [2/5] Baixando o Node...
  curl -L --fail -o node.zip https://nodejs.org/dist/v22.12.0/node-v22.12.0-win-x64.zip || goto erro
  tar -xf node.zip || goto erro
  move node-v22.12.0-win-x64 node >nul
  del node.zip
) else echo [2/5] Node ja instalado.
if exist "%BASE%\Engfy" if not exist "%BASE%\Engfy\.git\index" rmdir /s /q "%BASE%\Engfy"
if not exist "%BASE%\Engfy\.git\index" (
  echo [3/5] Baixando os livros do Nexus. Se abrir uma janela do GitHub, clique em autorizar.
  rem login do GitHub pelo navegador (Git Credential Manager), sem digitar senha no terminal
  git config --global credential.helper manager
  git config --global credential.https://github.com.provider github
  echo clonando >> "%BASE%\instalar-log.txt"
  git clone --filter=blob:none --no-checkout https://github.com/Kimijoao77/Engfy.git Engfy 2>> "%BASE%\instalar-log.txt" || goto erro
  cd Engfy
  git sparse-checkout set --no-cone /estudos/plano.json /estudos/progresso.json /estudos/livros/*/indice.json /estudos/livros/*/pt/ /estudos/livros/*/secoes/ /estudos/livros/*/quiz/ /estudos/livros/*/paginas/ /licoes/ /progresso/ /trilhas/ /ferramentas/ /ia-local/ /app/www/js/formula.js /automacao/gerador/conferir_senhas.py
  git checkout main 2>> "%BASE%\instalar-log.txt" || goto erro
  echo livros ok >> "%BASE%\instalar-log.txt"
  cd ..
) else echo [3/5] Livros ja baixados.
echo [4/5] Baixando o modelo de IA (uns 9 GB, demora)...
start "" /b "%OLL%\ollama.exe" serve >nul 2>&1
timeout /t 8 /nobreak >nul
"%OLL%\ollama.exe" pull qwen3:14b || goto erro
echo [5/5] Agendando para toda noite as 22:50...
schtasks /create /tn "Nexus IA local" /tr "\"%BASE%\Engfy\ia-local\rodar.bat\"" /sc daily /st 22:50 /f
echo.
echo ===== Pronto! Primeira rodada de teste agora... =====
call "%BASE%\Engfy\ia-local\rodar.bat" teste
type "%BASE%\log.txt"
echo.
echo Tudo certo. Pode fechar esta janela.
pause
exit /b 0
:erro
echo ERRO >> "%BASE%\instalar-log.txt"
echo.
echo Deu erro na etapa acima. Tire um print desta janela e mande para o Claude.
pause
exit /b 1
