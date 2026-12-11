# market-4u

Monitor de câmeras para mercadinho autônomo. Lê o vídeo da câmera da porta (RTSP),
detecta e rastreia pessoas com YOLO, conta entradas/saídas numa linha e **cruza isso
com o sistema de pagamento** para alertar quando alguém sai sem ter pago.

> O projeto **não tenta "ver" o furto** (esconder produto na bolsa): isso gera muito
> falso positivo. Ele compara *quem entrou/saiu* com *quem tem sessão paga*.

## Como funciona

```
câmera RTSP -> YOLO + ByteTrack -> linha da porta -> regras <- eventos do pagamento (HTTP)
                                                       |
                                                       v
                                      foto + clipe (8s antes / 6s depois) + Telegram
```

Regras:

| Alerta | Quando |
|---|---|
| `exit_without_payment` | alguém cruza a linha para fora e não há sessão encerrada (paga) nos últimos `exit_grace_seconds` |
| `occupancy_mismatch` | há mais pessoas dentro do que sessões ativas por mais de `occupancy_alert_after_seconds` |

Premissa: o cliente só entra com uma sessão aberta (QR/app/cartão) e o seu sistema avisa
quando ela termina.

## Instalação

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy config.example.yaml config.yaml
```

Configure as variáveis de ambiente (nada de senha dentro do arquivo versionado):

```powershell
$env:CAMERA_RTSP_URL = "rtsp://usuario:senha@IP_DA_CAMERA:554/stream1"
$env:TELEGRAM_BOT_TOKEN = "..."   # opcional: crie com o @BotFather
$env:TELEGRAM_CHAT_ID = "..."     # opcional
$env:EVENTS_TOKEN = "um-segredo-longo"
```

### Câmera Tuya

Nem toda câmera Tuya expõe RTSP. No app, procure por **ONVIF/RTSP** nas configurações do
dispositivo (costuma exigir criar usuário/senha local). Se o seu modelo não tiver, a
alternativa mais simples é trocar por uma câmera com RTSP (Intelbras, Reolink, Tapo...).
Teste a URL antes no VLC (*Mídia > Abrir fluxo de rede*).

## Calibrar a linha da porta

1. Grave um trecho de vídeo da porta (ou use a câmera ao vivo).
2. Rode com a janela aberta:

```powershell
python -m market4u --config config.yaml --show
# ou com um vídeo gravado:
python -m market4u --config config.yaml --show --source porta.mp4
```

3. Ajuste `line.p1`/`line.p2` até a linha amarela ficar no chão, na frente da porta.
   Se entrada/saída ficarem invertidas, troque `inside_sign` (1 ↔ -1). Tecla `q` fecha.

Com vídeo gravado, o relógio das regras é o real, então use só para calibrar a linha.

## Integração com o pagamento

O seu sistema envia eventos para o monitor:

```powershell
$h = @{ Authorization = "Bearer $env:EVENTS_TOKEN" }
$u = "http://127.0.0.1:8765/events"

# cliente abriu a sessão (passou QR / pagou entrada)
Invoke-RestMethod $u -Method Post -Headers $h -ContentType application/json -Body '{"type":"session_start","session_id":"abc123"}'

# cliente finalizou a compra / pagou (libera a saída por exit_grace_seconds)
Invoke-RestMethod $u -Method Post -Headers $h -ContentType application/json -Body '{"type":"session_end","session_id":"abc123"}'

# dono/repositor vai entrar: suspende alertas por 10 min
Invoke-RestMethod $u -Method Post -Headers $h -ContentType application/json -Body '{"type":"pause","seconds":600}'
```

`GET /state` mostra pessoas dentro, sessões ativas e se está pausado. O servidor escuta só em
`127.0.0.1` por padrão; para outra máquina, mude `events_server.host` e defina `token`
(obrigatório fora de localhost).

## Testes

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

Os testes cobrem geometria da linha, regras, servidor de eventos, geração de clipes e o
pipeline com um detector simulado. **Não** cobrem o modelo YOLO nem a câmera real: valide
na sua porta antes de confiar.

## Limitações conhecidas

- Câmera precisa pegar a porta de cima/de frente, com a linha visível. Duas pessoas
  coladas ou uma porta de passagem muito estreita podem se fundir em uma detecção.
- Crianças no colo, carrinhos e sacolas grandes podem errar a contagem. Use
  `occupancy_tolerance` e **sempre revise o clipe antes de acusar alguém**.
- Não cobre furto dentro da loja (prateleira). Para isso, sensores de peso/RFID são mais
  confiáveis que visão.

## Privacidade (LGPD)

Avise com placa visível que há monitoramento por câmeras e que as imagens são gravadas.
Este projeto não faz reconhecimento facial. Guarde os clipes só pelo tempo necessário
(a pasta `alerts/` não é versionada) e restrinja o acesso a eles.
