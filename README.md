# Botija — monitor Hyperliquid HIP-3

Projeto independente do Trafulha Markets e do Trafulha Sports. Versão inicial: análise e simulação **sem executar ordens financeiras**.

## Funções

- Descobre todas as DEX e mercados HIP-3 acessíveis pela API oficial da Hyperliquid e guarda o inventário em CSV.
- Reconhece correspondências por símbolo com diretórios oficiais de empresas cotadas nos EUA; marcas coincidentes podem representar instrumentos diferentes e precisam de verificação.
- Consulta o calendário de resultados e recomendações de analistas da Finnhub (conforme subscrição).
- Envia Telegram sobre datas próximas, um resumo diário e hipóteses de estudo quando há resultados recentes comparáveis.
- Antes de um alerta LONG/SHORT de estudo, verifica o bid/ask do livro de ordens e o respetivo instante. Nunca usa o mark como preço de entrada.
- Simula margem, leverage, stop-loss, take-profit e perdas teóricas. **Não executa ordens, nem garante um limite de perda.**
- Guarda os CSV e a cache em DATA_DIR. Deduplica notificações com a cache.

## Instalar localmente

1. Instala Python 3.11+.
2. Instala dependências: python -m pip install -r requirements.txt
3. Copia .env.example para .env, preenche a chave Finnhub e o bot Telegram. **Nunca publiques .env.**
4. Inicia: python monitor.py

## Deploy isolado no Railway

Cria um projeto independente chamado Botija, liga **Enfas29/Botija_bot** e define o comando de arranque: python monitor.py.

Variáveis obrigatórias para dados/alertas:
- FINNHUB_API_KEY — chave Finnhub
- TELEGRAM_TOKEN — token do bot
- CHAT_ID — identificador da conversa

Variáveis operacionais:
- MODE=loop
- SCAN_INTERVAL_MIN=15
- SEND_DAILY_SUMMARY=1
- DATA_DIR=/data (se houver volume persistente montado em /data)
- MIN_VOLUME_24H=1000000
- MAX_SPREAD_PCT=0.3
- PAPER_BALANCE_USDC=1000
- LEVERAGE_EXAMPLE=2
- RISK_PCT=0.5
- STOP_PCT=2
- TAKE_PCT=4
- MAX_MARGIN_PCT=10

É importante usar um volume persistente (se disponível) para preservar o histórico e evitar repetição de alertas. O serviço é worker e não precisa de domínio público/porta HTTP.

## Limites e segurança

- A listagem inclui **todos os HIP-3 acessíveis**, mas só tenta interpretar como ações as correspondências com tickers cotados nos EUA. Não afirma cobrir todas as empresas mundiais.
- Coincidência de ticker não prova que o contrato acompanha exatamente a ação: verificar ativo de referência, fontes de preços, horários e termos do mercado.
- Se o endpoint Finnhub não estiver no plano API, não inventa resultados ou sinais.
- Resultados trimestrais não são quinzenais e não antecipam a reação do mercado.
- As mensagens LONG/SHORT são uma classificação exploratória, não aconselhamento financeiro nem execução de ordens.
- O stop-loss mostrado é ilustrativo, não é uma ordem colocada na Hyperliquid; o preço real pode divergir por spreads, funding e volatilidade.
- Os tokens Finnhub/Telegram ficam apenas nas variáveis do Railway (nunca no repositório). Se foram partilhados numa conversa, é aconselhável regenerá-los.

## Fontes e documentação oficial

- https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals
- https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint
- https://www.nasdaqtrader.com/Trader.aspx?id=symboldirdefs
- https://finnhub.io/docs/api


## V0.2 — carteira virtual (dinheiro fictício)

- Saldo inicial de **1.000 USDC virtuais**, criado apenas na primeira execução. Não reseta após reinícios; fica guardado em `DATA_DIR/paper_wallet.sqlite3`.
- Só abre operações simuladas em estudos com dados de resultados recentes e hipóteses LONG/SHORT que passem os filtros. Não negocia com fundos verdadeiros.
- Entrada teórica ao ask (LONG) ou bid (SHORT), com derrapagem e taxa aproximadas. Saída ao lado oposto do livro, quando atinge o stop, take ou prazo máximo (72 horas).
- Reserva 30% do saldo inicial, risco até 0,5% da equity por operação, margem até 10% e máximo 4 posições simultâneas por defeito.
- Conserva histórico de ordens fictícias, lucro realizado, posições abertas e uma outbox de Telegram persistente. O relatório diário informa o saldo, margem e P&L aproximados.
- A simulação **não modela funding efetivo, liquidação real, falhas de execução ou a profundidade de liquidez completa**; os números não são lucros reais.
- A carteira é independente da Hyperliquid e de qualquer endereço de carteira.

## V0.2 — publicações oficiais de empresas

O Botija consulta fontes oficiais e apresenta links e datas, sem fazer previsões automáticas só com títulos:

- **SEC EDGAR**: 10-K, 10-Q, 8-K, 6-K, 20-F e 40-F. A API oficial é pública, mas exige um User-Agent identificável com um **email de contacto verdadeiro**. Define `SEC_USER_AGENT=Botija Pesquisa contacto@teudominio.pt` (com o teu próprio email).
- **Sites oficiais**: a Finnhub devolve o site empresarial; o robô procura RSS/Atom no **domínio da empresa** e acompanha títulos e datas. Se não existir feed acessível, regista essa limitação e não inventa notícias. Sites que redirecionam para terceiros não são automaticamente classificados como oficiais.
- Varre todos os símbolos reconhecidos de forma **rotativa**: até 5 empresas por ronda por defeito, controlando pedidos às APIs. Assim, não promete verificar todas exatamente no mesmo instante.
- Resultados financeiros 10-Q são normalmente trimestrais. 8-K e comunicados dependem dos acontecimentos, não de uma publicação quinzenal obrigatória.
- As mensagens identificam a data e uma ligação à fonte; nenhuma publicação abre posições por si só.

## Configuração adicional V0.2

```dotenv
PAPER_ENABLED=1
PAPER_BALANCE_USDC=1000
PAPER_FEE_PCT=0.05
PAPER_SLIPPAGE_PCT=0.05
PAPER_MAX_OPEN=4
PAPER_RESERVE_PCT=30
PAPER_MAX_HOLD_HOURS=72
PAPER_MAX_EXIT_SPREAD_PCT=5
OFFICIAL_MONITOR_ENABLED=1
OFFICIAL_PER_CYCLE=5
# SEC_USER_AGENT=Botija Pesquisa TUA_EMAIL_REAL
```

**Não coloques segredos nem frases de recuperação no GitHub.** O SEC_USER_AGENT tem de ter um contacto real, por isso o acompanhamento SEC só é ativado após configuração dessa variável.

### Testar localmente

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```
