#!/bin/sh
# Instala o renderizador do Note4C no Pi (rodar com sudo; arquivos antes copiados para /tmp).
# Config de ambientes e token ficam so no Pi, fora do repositorio.
set -e
D=/opt/automacao/note4c
mkdir -p $D/fonts
cd $D/fonts
for w in Medium SemiBold Bold; do
  [ -s BarlowCondensed-$w.ttf ] || curl -sfL -o BarlowCondensed-$w.ttf \
    https://raw.githubusercontent.com/google/fonts/main/ofl/barlowcondensed/BarlowCondensed-$w.ttf
done
cp /tmp/render.py $D/render.py
cp /tmp/note4c-render.service /etc/systemd/system/
[ -f $D/config.json ] || cp /tmp/config.example.json $D/config.json
if [ ! -f $D/server.env ]; then
  umask 077
  printf 'NOTE4C_TOKEN=%s\n' "$(grep '^note4c_token' /opt/automacao/esphome/secrets.yaml | cut -d'"' -f2)" > $D/server.env
fi
systemctl daemon-reload
ls -la $D/fonts
