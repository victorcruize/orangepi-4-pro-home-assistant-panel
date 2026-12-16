# SmartThings na nuvem acabou: ar-condicionado Samsung 100% local

Registro de uma mudança de plataforma e de como o sistema se adaptou. Sem endereços, nomes de rede nem inventário: esses ficam em `privado/`.

## O que aconteceu

Em 15/12/2026 a Samsung passou a exigir um plano pago de API para a integração SmartThings do Home Assistant. O plano individual (Developer) não é vendido em todos os países, e o Brasil ficou de fora ("Country Not Supported"). Resultado: a integração em nuvem entra em `setup_retry` com `API quota exceeded` e os aparelhos Samsung que dependiam dela somem do Home Assistant. Token pessoal (PAT) não resolve: expira em 24 h e também foi cortado em 15/12.

Os ares-condicionados eram controlados só por essa integração.

## A solução

[LocalThings](https://github.com/mbillow/localthings) (componente da comunidade, v0.41.0): fala CoAP sobre DTLS direto com o eletrodoméstico, na rede local, sem conta e sem nuvem. A configuração pede só o IP do aparelho; no primeiro aparelho ele consulta uma vez um identificador público da Samsung.

Compatível com a geração atual dos ares (plataforma `ARA-WW-TP1`). Aparelhos de 2018–2022 usam outra interface (HTTPS na porta 8888) e pedem um token do próprio aparelho.

## Como foi feito

1. Código do componente lido antes de instalar: sem chamadas a destinos estranhos e sem execução de comandos do sistema.
2. Copiado para `custom_components/localthings` (sem HACS) e Home Assistant reiniciado.
3. Descoberta dos IPs: o SSDP não enxerga os ares. Funcionou chamar o fluxo de configuração do LocalThings contra cada host ativo da sub-rede e ver quais respondem como eletrodoméstico.
4. As entidades novas receberam os **mesmos ids** das antigas (clima e sensores de temperatura, umidade, potência e energia); as da nuvem foram renomeadas com sufixo `_nuvem`. Assim painéis, dashboards e automações voltaram a funcionar sem regravar nada.
5. Validado: leitura de estado, mudança de temperatura-alvo com restauração, luz do painel do aparelho, e uso real nos painéis.

## Lições

- Antes de mexer: backup do registro de entidades (`core.entity_registry`) e da configuração do Home Assistant.
- Procurar o aparelho por tentativa exige cuidado: o fluxo de configuração **cria a entrada** quando acerta. Aceitável para ares; revisar se o alvo pode ser outro tipo de aparelho.
- Aparelho em Wi-Fi com economia de energia pode demorar a responder; reconectá-lo ajuda a achá-lo.
- IP muda: reservar o endereço de cada ar no roteador.
- É engenharia reversa da comunidade: um firmware novo da Samsung pode quebrar. Manter as entidades `_nuvem` e este registro facilita voltar.

## Acesso remoto aos hubs

Em paralelo, os hubs ganharam Tailscale (acesso por SSH de qualquer rede). O kernel do Orange Pi 4 Pro usado não tem o módulo `tun`, então o `tailscaled` roda com `--tun=userspace-networking` (em `/etc/default/tailscaled`) e o acesso é pelo Tailscale SSH. Cada computador usa a própria chave SSH, que nunca sai dele.

## Segurança do Home Assistant

O aviso de 11/12/2026 (falha crítica na biblioteca `orjson`) pede Home Assistant 2026.12.2 ou superior e atualização do ESPHome. Para instalação em contêiner: baixar a imagem nova e recriar o contêiner, com backup antes.
