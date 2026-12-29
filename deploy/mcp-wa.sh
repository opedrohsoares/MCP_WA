#!/usr/bin/env bash
# Instala e opera o conector. Rode na máquina em que os contêineres ficam.
# Nenhum comando mostra senha, chave ou token na tela.
set -euo pipefail
umask 077
cd "$(dirname "$0")"

SENHA='senha-do-conector.txt'
SINAL=/config/login-aberto
TRANSC='transcritor.env'

uso() {
  cat <<'T'
Uso: ./mcp-wa.sh <comando>

  configurar vps|tunel ENDEREÇO   cria os arquivos de configuração e a senha do conector
  parear                          mostra o QR Code, conecta o WhatsApp e sobe tudo
  login abrir [SEGUNDOS]          abre a página de senha (padrão: 600 segundos; máximo: 3600)
  login fechar | login estado
  verificar                       confere se está tudo no ar e protegido
  transcricao ligar|desligar|estado
                                  transcreve áudios e vídeos nas leituras (opcional, usa a OpenRouter)
  revogar                         derruba todos os acessos e cria senha e chave novas
T
}
erro() { echo "ERRO: $*" >&2; exit 1; }
configurado() { [ -f .env ] && [ -f auth.env ] || erro "rode antes: ./mcp-wa.sh configurar vps|tunel ENDEREÇO"; }
valor() { sed -n "s/^$2=//p" "$1" | tail -n 1 | tr -d "'\""; } # linha repetida: vale a última, como no Compose
openwa() { docker compose exec -T openwa node - "$@" < lib/openwa.cjs; }
no_filtro() { docker compose exec -T filtro sh -c "$1"; }

# Troca o arquivo de uma vez: uma falha no meio não deixa conteúdo pela metade. Lê da entrada.
grava() { cat > "$1.novo" && chmod 600 "$1.novo" && mv -f "$1.novo" "$1"; }

# Cria uma senha, grava-a no arquivo e devolve só o hash (bcrypt).
# O arquivo só muda depois que o hash existe: se o Docker falhar, a senha antiga continua lá.
nova_senha() {
  local imagem senha hash
  imagem=$(sed -n 's/^ *image: \(caddy@[^ ]*\).*/\1/p' docker-compose.yml)
  senha=$(openssl rand -hex 16)
  hash=$(printf %s "$senha" | docker run --rm -i "$imagem" caddy hash-password --bcrypt-cost 12) && [ -n "$hash" ] || return 1
  printf '%s\n' "$senha" | grava "$SENHA"
  printf %s "$hash"
}
grava_auth() { # hash, chave. Aspas simples: o hash tem "$", que o Compose interpretaria
  [ -n "$1" ] || erro "não foi possível gerar o hash da senha"
  printf "PASSWORD_HASH='%s'\nPROXY_BEARER_TOKEN='%s'\n" "$1" "$2" | grava auth.env
}

# Troca ou acrescenta uma linha VARIÁVEL=valor num arquivo de ambiente, sem mostrar o conteúdo.
troca() { { grep -v "^$2=" "$1" || true; printf '%s=%s\n' "$2" "$3"; } | grava "$1"; }
com_transcricao() { [[ ":$(valor .env COMPOSE_FILE):" == *":transcricao.yml:"* ]]; }

configurar() {
  local modo=${1:-} host=${2:-}
  [ "$modo" = vps ] || [ "$modo" = tunel ] || { uso >&2; exit 1; }
  [[ $host =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] ||
    erro "informe só o nome, em minúsculas, sem https:// (ex.: mcp.seudominio.com.br)"
  [ ! -e .env ] || erro "já existe um .env nesta pasta. Para mudar o endereço, edite PUBLIC_HOST nele e rode: docker compose up -d"
  local hash
  hash=$(nova_senha) || erro "não foi possível gerar o hash da senha. O Docker está rodando?"
  grava_auth "$hash" ""
  if [ "$modo" = tunel ] && [ ! -e tunel.env ]; then echo "TUNNEL_TOKEN=" | grava tunel.env; fi
  printf 'COMPOSE_FILE=docker-compose.yml:%s.yml\nPUBLIC_HOST=%s\nAPI_KEY_PEPPER=%s\nAPI_MASTER_KEY=%s\nPERMITIR_ESCRITA=false\n' \
    "$modo" "$host" "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" | grava .env
  echo "Configurado para https://$host/mcp"
  echo "A senha do conector está em $PWD/$SENHA"
  echo "Guarde-a num gerenciador de senhas e apague o arquivo depois de conectar."
  if [ "$modo" = tunel ]; then echo "Agora preencha TUNNEL_TOKEN em $PWD/tunel.env (guia: tunel/README.md)."; fi
  echo "Próximo passo: ./mcp-wa.sh parear"
}

parear() {
  configurado
  if [ -f tunel.env ] && [[ $(valor .env COMPOSE_FILE) == *tunel* ]] && [ -z "$(valor tunel.env TUNNEL_TOKEN)" ]; then
    erro "preencha TUNNEL_TOKEN em tunel.env"
  fi
  docker compose up -d openwa
  if [ -n "$(valor auth.env PROXY_BEARER_TOKEN)" ]; then
    openwa parear manter-chave
  else
    local chave
    chave=$(openwa parear)
    grava_auth "$(valor auth.env PASSWORD_HASH)" "$chave"
  fi
  docker compose up -d
  echo "Tudo no ar. Próximo passo: ./mcp-wa.sh verificar"
}

login() {
  configurado
  local seg=${2:-600} id
  case ${1:-} in
    abrir)
      [[ $seg =~ ^[0-9]{1,4}$ ]] && [ "$seg" -ge 1 ] && [ "$seg" -le 3600 ] || erro "informe de 1 a 3600 segundos"
      # Só apaga o sinal se ninguém reabriu depois: o conteúdo identifica esta abertura.
      id="$(date +%s)-$$"
      # Um comando só abre e agenda o fechamento: não há como a página ficar aberta sem prazo.
      docker compose exec -d filtro sh -c "echo $id > $SINAL; sleep $seg; [ \"\$(cat $SINAL)\" = $id ] && rm -f $SINAL"
      no_filtro "for i in 1 2 3 4 5 6 7 8 9 10; do [ -f $SINAL ] && exit 0; sleep 1; done; exit 1" || erro "a página de senha não abriu"
      echo "Página de senha aberta por $seg segundos." ;;
    fechar) no_filtro "rm -f $SINAL"; echo "Página de senha fechada." ;;
    estado) no_filtro "[ -f $SINAL ] && echo aberta || echo fechada" ;;
    *) uso >&2; exit 1 ;;
  esac
}

verificar() {
  configurado
  local falhas=0 host s
  host=$(valor .env PUBLIC_HOST)
  confere() { # descrição, obtido, esperado
    if [ "$2" = "$3" ]; then echo "OK     $1"; else echo "FALHA  $1: obtido '$2', esperado '$3'"; falhas=$((falhas + 1)); fi
  }
  for s in $(docker compose config --services); do
    confere "contêiner $s" "$(docker compose ps --format '{{.State}}' "$s")" running
  done
  confere "sessão do WhatsApp" "$(openwa estado || true)" ready
  confere "login exigido no MCP (rede interna)" \
    "$(no_filtro "wget -S -O /dev/null --post-data '{}' http://auth:8080/mcp 2>&1" | sed -n 's/^ *HTTP\/[0-9.]* \([0-9]*\).*/\1/p' | head -1)" 401
  s=$(docker compose port openwa 2785 2>/dev/null || true)
  case $s in
    '' | :0) echo "OK     painel não publicado" ;; # conforme a versão do Compose, vem vazio ou ":0"
    127.0.0.1:2785) echo "AVISO  o painel está publicado em 127.0.0.1:2785: tire painel.yml do COMPOSE_FILE quando terminar" ;;
    *) confere "painel só em localhost" "$s" 127.0.0.1:2785 ;;
  esac
  for s in / /mcp /api/sessions /.auth/login; do
    [ "$s" != /.auth/login ] || [ "$(login estado)" = fechada ] || { echo "AVISO  a página de senha está aberta"; continue; }
    confere "https://$host$s bloqueado para estranhos" \
      "$(curl -s -o /dev/null -m 20 -w '%{http_code}' "https://$host$s" || true)" 404
  done
  if com_transcricao; then
    # Sem o plugin ativo, o download ligado guardaria no servidor toda mídia recebida.
    confere "plugin que descarta a mídia recebida" "$(openwa plugin-estado || true)" enabled
    echo "AVISO  a transcrição está ligada: os áudios e vídeos das conversas lidas vão para a OpenRouter"
  else
    confere "download de mídia desligado" "$(docker compose exec -T openwa printenv MEDIA_DOWNLOAD_ENABLED)" false
    confere "sem chave do transcritor sobrando no OpenWA" "$(openwa tem-chave-transcritor || true)" nao
  fi
  if [ "$(docker compose exec -T openwa printenv PERMITIR_ESCRITA)" = true ]; then
    echo "AVISO  a escrita está LIGADA: o Claude pode enviar mensagens e alterar sua conta"
  fi
  [ "$falhas" = 0 ] || erro "$falhas verificação(ões) falharam. Veja \"Problemas comuns\" no guia."
  echo "Tudo certo."
}

transcricao() {
  configurado
  local base chave
  base=$(valor .env COMPOSE_FILE)
  case ${1:-} in
    ligar)
      if [ ! -f "$TRANSC" ]; then
        printf 'OPENROUTER_API_KEY=\nOPENWA_API_KEY=\nTRANSCRICAO_MODO=leitura\n' | grava "$TRANSC"
        echo "Criei $PWD/$TRANSC."
        echo "Preencha OPENROUTER_API_KEY nele (crie a chave em openrouter.ai, com limite de crédito)"
        echo "e rode de novo: ./mcp-wa.sh transcricao ligar"
        return 0
      fi
      [ -n "$(valor "$TRANSC" OPENROUTER_API_KEY)" ] || erro "preencha OPENROUTER_API_KEY em $TRANSC"
      com_transcricao || base="$base:transcricao.yml"
      # A ordem importa. 1: o openwa sobe com o plugin montado e o download ainda desligado.
      # O .env só muda no fim: se algo falhar antes, a instalação continua como estava.
      COMPOSE_FILE="$base" MEDIA_DOWNLOAD_ENABLED=false docker compose up -d openwa
      # 2: o plugin que descarta a mídia é ativado. Sem ele, o download guardaria tudo.
      openwa plugin || erro "a transcrição NÃO foi ligada. Veja: docker compose logs openwa"
      # 3: chave própria do transcritor, limitada à sessão, para baixar só o que vai transcrever.
      chave=$(openwa chave-transcritor) && [ -n "$chave" ] || erro "não foi possível criar a chave do transcritor. A transcrição NÃO foi ligada"
      troca "$TRANSC" OPENWA_API_KEY "$chave"
      # 4: só agora o download é ligado e o transcritor entra no caminho.
      troca .env COMPOSE_FILE "$base"
      troca .env MEDIA_DOWNLOAD_ENABLED true
      docker compose up -d --build
      echo "Transcrição ligada. O WhatsApp reconecta sozinho em cerca de um minuto."
      echo "Confira com: ./mcp-wa.sh verificar" ;;
    desligar)
      # A chave do transcritor é apagada sempre, mesmo com a transcrição já desligada: assim uma
      # falha anterior se conserta rodando o comando de novo. Se falhar, o resto segue e o comando acusa.
      local sobrou=''
      if openwa sem-transcritor; then
        [ ! -f "$TRANSC" ] || troca "$TRANSC" OPENWA_API_KEY ''
      else
        sobrou=1
      fi
      if com_transcricao; then
        base=":$base:"; base=${base//:transcricao.yml:/:}; base=${base#:}; base=${base%:}
        troca .env COMPOSE_FILE "$base"
      fi
      troca .env MEDIA_DOWNLOAD_ENABLED false
      docker compose up -d --remove-orphans
      for rede in $(docker network ls -q --filter label=com.docker.compose.project=mcp-wa --filter label=com.docker.compose.network=saida-transcritor); do
        docker network rm "$rede" >/dev/null 2>&1 || true
      done
      echo "Transcrição desligada. O download de mídia voltou a ficar desligado."
      echo "As transcrições já feitas continuam no volume transcritor-data. Para apagá-las:"
      echo "  docker volume ls -q | grep transcritor-data    e    docker volume rm NOME"
      [ -z "$sobrou" ] || erro "a chave do transcritor NÃO foi apagada no OpenWA e continua válida. Confira \"docker compose logs openwa\" e rode de novo: ./mcp-wa.sh transcricao desligar" ;;
    estado)
      if com_transcricao; then echo "ligada (modo: $(valor "$TRANSC" TRANSCRICAO_MODO | grep . || echo leitura))"; else echo desligada; fi ;;
    *) uso >&2; exit 1 ;;
  esac
}

revogar() {
  configurado
  local hash chave vol
  # Primeiro corta o acesso, depois troca as credenciais: se a troca falhar, o auth fica parado.
  # O volume guarda a chave que assina os tokens: sem ele, todos os tokens emitidos morrem.
  login fechar || true
  docker compose rm -sf auth
  # O nome real do volume vem da configuração que o Compose resolve (muda com o nome do projeto).
  # Sem o nome, ou se o volume continuar existindo, para aqui: os tokens antigos ainda valeriam.
  local parado='O auth ficou parado: resolva e rode ./mcp-wa.sh revogar de novo'
  vol=$(docker compose config | sed -n '/^volumes:/,$p' | sed -n '/^  auth-data:/,/^  [^ ]/s/^    name: //p')
  [ -n "$vol" ] || erro "não foi possível descobrir o nome do volume do auth. $parado"
  if docker volume inspect "$vol" > /dev/null 2>&1; then docker volume rm "$vol" > /dev/null || true; fi
  ! docker volume inspect "$vol" > /dev/null 2>&1 || erro "o volume $vol não foi apagado: os tokens antigos ainda valeriam. $parado"
  echo "Acessos cortados. Trocando a senha e a chave..."
  local falha='os acessos foram cortados, mas a senha e a chave NÃO foram trocadas. Não suba os serviços: confira "docker compose logs openwa" e rode ./mcp-wa.sh revogar de novo'
  chave=$(openwa chave) && [ -n "$chave" ] || erro "$falha"
  hash=$(nova_senha) && [ -n "$hash" ] || erro "$falha"
  grava_auth "$hash" "$chave"
  # A chave do transcritor também é credencial do OpenWA: é trocada junto, ou apagada se ele estiver desligado.
  if com_transcricao; then
    chave=$(openwa chave-transcritor) && [ -n "$chave" ] || erro "$falha"
    troca "$TRANSC" OPENWA_API_KEY "$chave"
  else
    openwa sem-transcritor || erro "$falha"
  fi
  docker compose up -d
  echo "Acessos revogados. Senha nova em $PWD/$SENHA"
  echo "Remova o conector antigo no Claude e conecte de novo com: ./mcp-wa.sh login abrir"
}

case ${1:-} in
  configurar | parear | login | verificar | revogar | transcricao) c=$1; shift; "$c" "$@" ;;
  *) uso; [ $# = 0 ] || exit 1 ;;
esac
