#!/usr/bin/env bash
# Sobe uma instância descartável em https://mcp.localhost, testa o filtro, o login e a
# revogação e apaga tudo. Não conecta nenhum WhatsApp. Precisa das portas 80 e 443
# livres, de Docker e de python3. Não rode numa máquina que já tenha o conector instalado.
set -euo pipefail
raiz=$(cd "$(dirname "$0")/.." && pwd)
if [ -n "$(docker ps -aq --filter label=com.docker.compose.project=mcp-wa)$(docker volume ls -q --filter label=com.docker.compose.project=mcp-wa)" ]; then
  echo "Já existe uma instalação mcp-wa neste Docker. Teste em outra máquina." >&2; exit 1
fi
tmp=$(mktemp -d "$HOME/.mcp-wa-teste.XXXXXX") # dentro da pasta pessoal: o Docker Desktop a enxerga
# O volume e a rede do transcritor ficam fora do compose depois do "transcricao desligar":
# por isso a limpeza também apaga o que sobrar com o rótulo do projeto.
limpa() {
  local f='label=com.docker.compose.project=mcp-wa' i
  (cd "$tmp/deploy" && docker compose down -v --remove-orphans) >/dev/null 2>&1
  for i in $(docker volume ls -q --filter "$f"); do docker volume rm "$i" >/dev/null 2>&1; done
  for i in $(docker network ls -q --filter "$f"); do docker network rm "$i" >/dev/null 2>&1; done
  rm -rf "$tmp"
}
trap limpa EXIT
mkdir "$tmp/deploy"
(cd "$raiz/deploy" && cp -R docker-compose.yml vps.yml tunel.yml painel.yml transcricao.yml caddy lib plugins mcp-wa.sh "$tmp/deploy/")
cp -R "$raiz/transcritor" "$tmp/transcritor" # transcricao.yml constrói a imagem a partir de ../transcritor
cd "$tmp/deploy"
e2e() { python3 -I "$raiz/tests/e2e.py" senha-do-conector.txt "$tmp/token.json" "$1"; }
escrita() { # valor de PERMITIR_ESCRITA
  sed -i.bak "s/^PERMITIR_ESCRITA=.*/PERMITIR_ESCRITA=$1/" .env
  docker compose up -d --wait openwa >/dev/null 2>&1
}
sobe() { docker compose up -d >/dev/null 2>&1; sleep 4; }

# Só nesta máquina: sem isto, o teste abriria as portas para a rede local.
sed -i.bak "s/'80:80', '443:443'/'127.0.0.1:80:80', '127.0.0.1:443:443'/" vps.yml
grep -q "'127.0.0.1:80:80', '127.0.0.1:443:443'" vps.yml || { echo "FALHA não foi possível restringir as portas do teste" >&2; exit 1; }
./mcp-wa.sh configurar vps mcp.localhost >/dev/null
docker compose up -d openwa >/dev/null 2>&1
chave=$(docker compose exec -T openwa node - chave < lib/openwa.cjs)
hash=$(sed -n "s/^PASSWORD_HASH='\(.*\)'/\1/p" auth.env)
printf "PASSWORD_HASH='%s'\nPROXY_BEARER_TOKEN='%s'\n" "$hash" "$chave" > auth.env
sobe

echo "== Painel do OpenWA"
portas() { docker compose "$@" config --format json | python3 -I -c 'import json,sys; print(*[f"{p.get("host_ip")}:{p["published"]}" for p in json.load(sys.stdin)["services"]["openwa"].get("ports", [])])'; }
[ -z "$(portas)" ] || { echo "FALHA painel publicado por padrão" >&2; exit 1; }
echo "OK    não publicado por padrão"
[ "$(portas -f docker-compose.yml -f vps.yml -f painel.yml)" = 127.0.0.1:2785 ] || { echo "FALHA painel.yml" >&2; exit 1; }
echo "OK    com painel.yml, só em 127.0.0.1"
echo "== Chave administrativa fora do log"
adm=$(docker compose exec -T openwa cat /app/data/.api-key)
[ "$adm" = "$(sed -n 's/^API_MASTER_KEY=//p' .env)" ] || { echo "FALHA a chave administrativa não é a do .env" >&2; exit 1; }
n=$(docker compose logs openwa 2>&1 | grep -cF "$adm" || true)
[ "$n" = 0 ] || { echo "FALHA a chave administrativa aparece no log" >&2; exit 1; }
echo "OK    a chave administrativa não aparece no log"
echo "== Rede do túnel"
redes() { docker compose -f docker-compose.yml -f tunel.yml config --format json | python3 -I -c 'import json,sys; print(*sorted(json.load(sys.stdin)["services"][sys.argv[1]]["networks"]))' "$1"; }
[ -f tunel.env ] || { echo "TUNNEL_TOKEN=" > tunel.env; }
[ "$(redes tunel)" = "entrada saida-tunel" ] || { echo "FALHA o túnel alcança outra rede além da entrada: $(redes tunel)" >&2; exit 1; }
[ "$(redes auth)" = "borda interna" ] || { echo "FALHA redes do auth: $(redes auth)" >&2; exit 1; }
[ "$(redes filtro)" = "borda entrada" ] || { echo "FALHA redes do filtro: $(redes filtro)" >&2; exit 1; }
echo "OK    o túnel só divide rede com o filtro"
echo "== Visitante com IP fora da Anthropic"
e2e estranho
echo "== Página de senha fechada (IPs locais liberados só para o teste)"
echo 'IPS_CLAUDE="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"' >> .env
sobe
e2e fechada
echo "== Página de senha aberta: fluxo completo do Claude"
if ./mcp-wa.sh login abrir 3601 >/dev/null 2>&1; then echo "FALHA janela acima de 3600 segundos aceita" >&2; exit 1; fi
echo "OK    janela acima de 3600 segundos recusada"
./mcp-wa.sh login abrir 120 >/dev/null
e2e aberta
echo "== Escrita: só o valor exato true liga"
escrita true; e2e escrita
for v in "" True 1 false; do echo "-- PERMITIR_ESCRITA=$v"; escrita "$v"; e2e leitura; done
echo "== Transcrição: complemento opcional"
no_openwa() { docker compose exec -T openwa "$@"; }
if grep -qx transcritor <<< "$(docker compose config --services)"; then echo "FALHA transcritor presente por padrão" >&2; exit 1; fi
[ "$(no_openwa printenv MEDIA_DOWNLOAD_ENABLED)" = false ] || { echo "FALHA download de mídia ligado por padrão" >&2; exit 1; }
echo "OK    desligada por padrão, com o download de mídia desligado"
./mcp-wa.sh transcricao ligar >/dev/null
if ./mcp-wa.sh transcricao ligar >/dev/null 2>&1; then echo "FALHA ligou sem a chave da OpenRouter" >&2; exit 1; fi
[ "$(./mcp-wa.sh transcricao estado)" = desligada ] || { echo "FALHA estado sem a chave" >&2; exit 1; }
echo "OK    não liga sem a chave da OpenRouter"
sed -i.bak 's/^OPENROUTER_API_KEY=.*/OPENROUTER_API_KEY=sk-or-teste/' transcritor.env # chave inventada: nada é transcrito aqui
./mcp-wa.sh transcricao ligar >/dev/null 2>&1
docker compose up -d --wait openwa >/dev/null 2>&1; sleep 4
[ "$(docker compose exec -T openwa node - plugin-estado < lib/openwa.cjs)" = enabled ] || { echo "FALHA plugin descarta-midia inativo com o download ligado" >&2; exit 1; }
[ "$(no_openwa printenv MEDIA_DOWNLOAD_ENABLED)" = true ] || { echo "FALHA download não ligou" >&2; exit 1; }
[ "$(no_openwa printenv STATUS_MEDIA_MAX_BYTES)" = 1 ] || { echo "FALHA a mídia dos status dos contatos seria guardada" >&2; exit 1; }
[ "$(docker compose exec -T openwa node - tem-chave-transcritor < lib/openwa.cjs)" = sim ] || { echo "FALHA o transcritor ficou sem chave própria" >&2; exit 1; }
echo "OK    plugin que descarta a mídia ativo antes do download"
[ "$(docker compose ps --format '{{.State}}' transcritor)" = running ] || { echo "FALHA transcritor parado" >&2; exit 1; }
rede() { docker compose config --format json | python3 -I -c 'import json,sys; print(*sorted(json.load(sys.stdin)["services"][sys.argv[1]]["networks"]))' "$1"; }
[ "$(rede transcritor)" = "interna saida-transcritor" ] || { echo "FALHA redes do transcritor: $(rede transcritor)" >&2; exit 1; }
[ "$(rede filtro)" = "borda publica" ] || { echo "FALHA redes do filtro: $(rede filtro)" >&2; exit 1; }
echo "OK    o transcritor só divide rede com o auth e o openwa"
e2e leitura
./mcp-wa.sh transcricao desligar >/dev/null 2>&1
docker compose up -d --wait openwa >/dev/null 2>&1; sleep 4
[ -z "$(docker compose ps -aq transcritor 2>/dev/null)" ] || { echo "FALHA transcritor continua depois de desligar" >&2; exit 1; }
[ "$(no_openwa printenv MEDIA_DOWNLOAD_ENABLED)" = false ] || { echo "FALHA download continua ligado" >&2; exit 1; }
[ "$(docker compose exec -T openwa node - tem-chave-transcritor < lib/openwa.cjs)" = nao ] || { echo "FALHA a chave do transcritor continua valendo depois de desligar" >&2; exit 1; }
[ -z "$(sed -n 's/^OPENWA_API_KEY=//p' transcritor.env)" ] || { echo "FALHA a chave do transcritor continua no transcritor.env" >&2; exit 1; }
echo "OK    desligar tira o transcritor e o download e apaga a chave dele"
e2e leitura
echo "== Depois de revogar"
./mcp-wa.sh revogar >/dev/null 2>&1
sleep 4
e2e revogado
[ "$(./mcp-wa.sh login estado)" = fechada ] || { echo "FALHA página aberta após revogar" >&2; exit 1; }
echo "OK    página fechada após revogar"
echo "Todos os testes passaram."
