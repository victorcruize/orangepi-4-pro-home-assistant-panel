# ZigBee e fechaduras

Roteiro de implantação da rede ZigBee local e das fechaduras Intelbras, e o que cada teste precisa provar.
Documento de planejamento: nada aqui foi executado na instalação real ainda. As decisões marcadas como
**a confirmar** dependem dos testes de campo e devem ser reescritas com o resultado medido.

Motivo de existir: a parte do sistema que depende de nuvem (climatização Samsung, interruptores Tuya oficiais)
continua funcionando mal sem internet. Controle de acesso não admite esse risco: uma porta que só abre com
internet é uma porta que trava quando a operadora cai. Por isso a rede de fechaduras é ZigBee local, sem nuvem.

## Papéis na rede

Uma rede ZigBee tem três papéis, e confundi-los é a origem da maior parte dos problemas de alcance.

| Papel | Quem exerce | Quantos | Repete sinal? |
|---|---|---|---|
| Coordenador | o adaptador USB no servidor | exatamente 1 | sim |
| Roteador | aparelhos alimentados pela rede elétrica | sem limite prático | sim |
| Dispositivo final | aparelhos a bateria | sem limite prático | **não** |

O coordenador cria a rede, guarda a chave de segurança, autoriza pareamentos e é o único ponto por onde o Home
Assistant fala com os aparelhos. Roteadores apenas repassam mensagens; não substituem o coordenador. Sem
coordenador não existe rede, mesmo com dezenas de roteadores instalados.

Consequência de projeto: **a fechadura é um dispositivo final** (bateria 18650) e não estende a rede. Ela precisa
de um roteador ao alcance dela. Resolver alcance com antena é menos eficaz que instalar um roteador no meio do
caminho.

Segundo limite, relevante para o grupo: **uma rede ZigBee não atravessa edificações.** Cada local (posto,
pousadas, escritório) precisa do próprio coordenador. Não há malha entre prédios.

## Equipamentos

| Equipamento | Papel | Estado |
|---|---|---|
| Sonoff ZBDongle-P (CC2652P, ZStack) | coordenador da rede principal | encomendado, não recebido |
| ZemiSmart M6 Matter ZigBee hub | redundância e segundo local | em mãos, a testar |
| Fechadura Intelbras MFR 2040 | dispositivo final | já instalada |
| Interruptores ZigBee com neutro | roteadores (malha) | previstos no projeto |

### Por que ZBDongle-P e não o -E

O conversor da comunidade para as fechaduras Intelbras usa comandos proprietários no *endpoint* 0, por uma
extensão do Zigbee2MQTT que depende de interfaces privadas do `zigbee-herdsman`. O ambiente validado pelo autor é
**ZStack (CC2652)**; o backend Ember (EFR32, usado pelo ZBDongle-E) é declarado experimental e não validado.
Para esse caso específico a escolha do chip não é indiferente.

### Por que o M6 não substitui o adaptador

O M6 é coordenador ZigBee, mas fechado: aceita apenas aparelhos certificados Tuya e entrega tudo ao Home
Assistant traduzido para **Matter**, que tem vocabulário limitado. As fechaduras Intelbras não respondem a
comandos padrão; exigem o Zigbee2MQTT com o conversor instalado, e o Zigbee2MQTT só opera um coordenador que ele
comanda diretamente.

Onde o M6 ganha do adaptador USB: **não depende do servidor** e **pode ficar em qualquer ponto da rede**. Daí os
dois usos previstos para ele.

1. **Segundo local** (uso preferencial). Para uma unidade secundária, instalar um servidor inteiro é
   desproporcional. O M6 liga no cabo de rede e reporta ao Home Assistant central, sem máquina e sem manutenção
   local. Como ZigBee não atravessa edificações, cada local precisa de coordenador próprio de qualquer forma.
2. **Ilha de redundância operacional.** Se o servidor parar, os aparelhos ligados ao M6 continuam respondendo
   pela rede local. Vale apenas se "a luz da área comum tem que acender com o servidor morto" for requisito
   declarado, e com poucos aparelhos bem escolhidos.

### A divisão não é por tipo de aparelho

Erro de leitura a evitar: **dividir por categoria** — tomadas e interruptores no M6, fechaduras e sensores no
adaptador. Essa divisão destrói o plano de malha, por um motivo único:

> Roteador só repete sinal dentro da própria rede.

Tomadas e interruptores são os roteadores. Se eles ficam no M6 e a fechadura no adaptador, são **duas redes
distintas**: os roteadores do M6 não repetem nada para a fechadura, que volta a ser um dispositivo final isolado
tentando falar direto com o coordenador. Soma-se a isso a disputa pelo mesmo espectro de 2,4 GHz — o custo da
interferência sem o benefício da malha. O mesmo vale para os sensores a bateria, que também são dispositivos
finais e são justamente quem mais depende de roteador próximo.

O adaptador não é o equipamento limitado dos dois: ele aceita praticamente qualquer aparelho ZigBee, tomadas
incluídas, enquanto o M6 aceita apenas certificados Tuya. Uma tomada ZigBee de marca sem certificação não pareia
no M6.

**Divisão correta, por criticidade e por local:** no local principal, tudo no adaptador, em rede única — fechadura,
sensores, tomadas e interruptores, estes últimos sustentando a malha dos dois primeiros. O M6 vai para outra
edificação, ou fica como ilha de redundância sabendo que **não reforça a malha da fechadura**. Cada aparelho
pareado no M6 é um aparelho que não está reforçando a rede onde importa.

## Alcance e instalação do coordenador

Faixas realistas para o CC2652P (+20 dBm), por salto:

| Cenário | Alcance |
|---|---|
| Linha de visada livre | 100 m ou mais |
| Interno, 1 a 2 paredes de alvenaria | 20 a 30 m |
| Interno, laje de concreto no caminho | 10 a 15 m |
| Parede metálica, quadro elétrico, espelho | próximo de zero |

Cuidados na instalação, em ordem de impacto:

- **Cabo extensor USB 2.0.** Maior ganho isolado. Porta USB 3.0 e a própria placa geram ruído em 2,4 GHz.
- **Pelo menos 1 m de distância do roteador Wi-Fi.**
- **Canal definido antes do primeiro pareamento.** Trocar depois obriga a reparear todos os aparelhos.
- **Sem caixa metálica ou rack fechado.**

Com interruptores ZigBee com neutro no projeto, o adaptador pode ficar no servidor: a malha dos interruptores leva
o sinal até as portas. As alternativas `ser2net` (adaptador em máquina remota, serial exposta por TCP) e
coordenador de rede de fábrica (SLZB-06) ficam como reserva, caso a malha não cubra algum ponto.

## Interruptores como malha

**Com neutro é requisito, não preferência.** Interruptor sem neutro se alimenta pela lâmpada, trabalha com pouca
energia, costuma exigir *bypass* e não cumpre bem o papel de roteador. Com neutro, tem alimentação plena e repete
sinal de forma estável. Vantagem sobre tomadas: fica na caixa de parede, distribuído pela edificação, de modo que
a própria instalação elétrica vira a malha.

Regras de compra e pareamento:

- **Confirmar "ZigBee 3.0" na embalagem.** Tuya e similares vendem o mesmo interruptor em versão Wi-Fi e ZigBee,
  com aparência quase idêntica. A versão Wi-Fi não entra na malha e mantém a dependência de nuvem.
- **Parear na posição final**, não na bancada: a rota é decidida no pareamento.
- **Ordem: roteadores primeiro, fechadura por último.** Assim ela nasce com um roteador próximo como pai.
- **Pelo menos um roteador a cerca de 10 m da porta da fechadura.** É a única exigência específica dela.
- **Firmware importa.** Aparelho barato aceita filhos e depois os derruba, e esse é o motivo clássico de rede
  ZigBee instável. Para padronização em volume, vale a marca.

Os interruptores Tuya já instalados são **Wi-Fi**, não ZigBee: continuam no Tuya Local (ver
[DISPOSITIVOS.md](DISPOSITIVOS.md)) e não entram nesta malha.

## Fechaduras Intelbras

### MFR 2040 — candidata

Existe conversor da comunidade para a linha MFR, com travar e destravar, posição reportada, cadastro de pessoas,
digitais, PINs pessoais, permissões por período, rotina semanal, senhas de uso único e histórico local de acessos.
Modelos declarados pelo autor: testado em MFR 3000 V; experimentais MFR 1001, MFR 4000 e MFR 7000. **A MFR 2040
não está na lista.** Duas limitações relevantes: o conversor suporta **uma fechadura por instalação**, e o
ambiente validado é ZStack.

Diagnóstico previsto, quando o adaptador chegar: parear a fechadura no Zigbee2MQTT, ler o identificador de modelo
que aparece na mensagem de aparelho não suportado e comparar com os da lista. Se for um dos conhecidos, funciona.
Se for novo, o caminho é acrescentá-lo ao conversor como experimental e verificar quais comandos respondem.

### MFD 2020 D — sem caminho viável

Pertence ao ecossistema Easy4ip/Dahua (Mibo), não Tuya. Sem suporte no Home Assistant por nenhuma integração
conhecida. Três consequências:

- As integrações Tuya e Tuya Local já existentes nunca vão enxergá-la.
- Não tem entrada com fio externa, então o padrão de relé em ESP32 usado nos portões PPA não se aplica.
- O modo autônomo exige remover fisicamente o módulo ZigBee.

A central MCA da Intelbras **exige internet**, o que reprova o requisito de operação local. O único caminho
documentado pela comunidade é a API de nuvem `easy4ipcloud`, com assinatura HMAC-SHA256 e consulta a cada 5
minutos, sujeita a bloqueio da conta pelo fabricante. Não atende ao projeto.

## Roteiro do primeiro teste — somente M6

Escopo desta rodada: validar o M6 e o requisito de operação sem internet. A fechadura fica para a segunda rodada,
depois da chegada do adaptador.

1. **Registrar o canal Wi-Fi de 2,4 GHz do roteador**, o IP do roteador e a faixa de DHCP. O canal ZigBee será
   escolhido a partir desse dado.
2. **Ligar o M6 por cabo de rede**, não por Wi-Fi: um concentrador de automação em Wi-Fi disputa o mesmo espectro
   dos aparelhos que comanda.
3. **Reservar o IP do M6 por MAC no DHCP.** Se o IP mudar depois, a integração quebra por um motivo difícil de
   relacionar à causa.
4. **Parear um aparelho ZigBee qualquer de bancada**, apenas para servir de alvo no passo 6. Não usar um
   aparelho destinado à malha definitiva: ele teria de ser removido e repareado no adaptador depois.
5. **Conectar ao Home Assistant.** O Home Assistant em contêiner, que é o caso do [servidor](CTRL-00.md), não traz
   suporte a Matter embutido como o HAOS: é preciso subir um contêiner `python-matter-server` à parte. Se o Home
   Assistant não encontrar o M6, essa é a causa provável.
6. **Retirar o cabo WAN do roteador**, mantendo a rede interna de pé, e esperar **10 minutos** antes de testar.
   Alguns aparelhos só revelam dependência de nuvem depois do primeiro tempo esgotado.

Registrar os três resultados separadamente, porque um pode falhar sem os outros: **o comando funciona**, **o
estado atualiza na interface**, **a automação dispara**.

Não fazer nesta rodada: parear aparelhos em volume antes de decidir o canal (cada um pareado é um a reparear
depois), mexer na fechadura (sem coordenador não há como ler o identificador dela) e instalar o Zigbee2MQTT (sem
coordenador ele apenas sobe e reclama).

### Dados a coletar em campo

- **Etiqueta da MFR 2040** (dentro do compartimento de bateria): modelo e código. Pode responder de imediato se o
  conversor a reconhece.
- **Distância entre o servidor e a porta da fechadura**, e quantas paredes no caminho. Define se há necessidade de
  roteador intermediário desde o primeiro dia.

## Roteiro da segunda rodada — adaptador e fechadura

Pendente da chegada do adaptador. Ordem prevista: adaptador com cabo extensor, escolha do canal (25 ou 26, fora da
faixa mais usada pelo Wi-Fi, **a confirmar** com o canal medido no passo 1), serviço `zigbee2mqtt` no
[`docker-compose.yml`](../ctrl-00/automacao/docker-compose.yml), pareamento dos interruptores e, por último, a
fechadura.

Observação de segurança para quando o serviço for criado: o Zigbee2MQTT reescreve o próprio `configuration.yaml`
e grava nele a **chave da rede ZigBee**. Esse arquivo não pode ser versionado. O padrão do repositório se aplica:
arquivo `.example` no repositório, arquivo real ignorado pelo Git, segredos em `.env`.
