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

## V0.3 — revisão de fontes indicada por Lucas

O Botija cria **`fontes_empresas.csv`** no volume `/data`, com as referências de pesquisa associadas a cada mercado HIP-3 com símbolo reconhecido nos EUA. Nas mensagens de resultados e nas entradas virtuais, envia também uma lista de páginas para conferir:

- **Site da empresa** (quando disponibilizado no perfil da Finnhub): relatórios originais e comunicados. A leitura automática continua limitada a RSS/Atom detetados no próprio domínio.
- **SEC / EDGAR**: documentos 10-Q, 10-K, 8-K etc. e o **CIK** oficial, quando o mapeamento automático SEC está autorizado e disponível. Sem CIK confirmado, apresenta uma ligação genérica de pesquisa; não inventa números.
- **Yahoo Finance**: página de *Analysis* com estimativas e opiniões de analistas. É uma **ligação para revisão humana**, não extração automática de valores do Yahoo; os cálculos automáticos de estimativas/recomendações continuam a usar a API da Finnhub quando disponível.
- **Investing.com**: ligação de pesquisa pelo ticker para rever resultados publicados e expectativas. O Botija não faz extração automática de valores deste site.
- **TradingView**: gráfico da **ação subjacente**, para análise e validação visual. Se a bolsa não for confirmadamente Nasdaq, o ticker deverá ser verificado manualmente. A carteira de demonstração do TradingView **não está sincronizada** com os 1000 USDC fictícios do Botija.

**Atenção:** o contrato HIP-3 na Hyperliquid e a ação em bolsa não são a mesma coisa. O preço de entrada/saída da carteira fictícia é exclusivamente o bid/ask da Hyperliquid; o preço no TradingView/Yahoo/Investing não é substituto. Os links não alteram a decisão automática e não provam que um contrato representa exatamente a ação.

Para a SEC funcionar automaticamente, é necessário configurar `SEC_USER_AGENT` no Railway com o nome do projeto e um email de contacto válido do responsável. Esta informação não está configurada por defeito, e por isso a leitura SEC pode permanecer desativada.


## V0.4 — comparação de resultados e alvo de ±3% no paper trading

**Esta versão não utiliza dinheiro verdadeiro.** A estratégia é uma hipótese de investigação a validar com histórico suficiente e dados publicados antes das operações, não uma regra de lucro garantido.

### Como interpreta os resultados

1. **Antes da publicação:** guarda as estimativas da Finnhub para EPS (lucro por ação) e receitas **em data anterior ao dia anunciado**. Não inventa estimativas históricas se o robô não as tiver guardado.
2. **Depois da publicação:** calcula as diferenças e as surpresas percentuais: `(real - esperado) / abs(esperado) * 100`. Exige EPS **e** receitas acima das estimativas por mais de 1% para uma hipótese LONG, ou ambos abaixo em mais de 1% para uma hipótese SHORT. Divergências, valores em falta ou estimativas não guardadas bloqueiam uma nova operação virtual.
3. **Confirmação:** identifica a data e os links para consultar os documentos oficiais, analistas e gráficos. A comparação ainda usa a Finnhub, **não verifica automaticamente o texto integral da apresentação original** e não avalia o *guidance* futuro. Uma publicação acima das estimativas pode provocar queda na cotação, e o inverso também acontece.

Para entradas fictícias, só aceita anúncios dos últimos **2 dias** por defeito, bid/ask da Hyperliquid e os filtros de liquidez existentes. O livro de ordens pode já ter incorporado a notícia; não é uma estratégia de lucro garantido.

### Objetivo simulado: +3% ou -3% do capital usado como margem

- Alavancagem de referência `1x`; objetivos de retorno líquido estimado `+3% / -3%` **sobre a margem de cada posição**, com comissão estimada à entrada/saída.
- Com 1.000 USDC fictícios na conta, a posição pode ser muito menor; uma perda de 3% sobre a posição não equivale a uma perda de 3% do saldo total.
- Máximo teórico de risco do saldo por posição `RISK_PCT=0.5`, com reserva de 30% e até 4 posições simultâneas.
- Verificação de preços das posições abertas aproximadamente de **30 em 30 segundos**, enquanto as análises financeiras continuam com intervalo de 15 minutos.
- **O stop não garante -3% como perda máxima.** A simulação fecha ao preço observável depois de detetar o movimento, pelo que pode perder mais por diferenças no preço, liquidez, comissões, volatilidade e falha da ligação; funding não está incluído.
- Posições virtuais já existentes guardam o seu stop/take original. As alterações aplicam-se a posições novas.

Definições de Railway:

```dotenv
PAPER_ENABLED=1
PAPER_BALANCE_USDC=1000
LEVERAGE_EXAMPLE=1
STOP_PCT=3
TAKE_PCT=3
RISK_PCT=0.5
PAPER_POLL_SECONDS=30
PAPER_MAX_REPORT_AGE_DAYS=2
SCAN_INTERVAL_MIN=15
```

Quando for fornecido o site dos analistas, verificar primeiro se disponibiliza API ou dados históricos autorizados, com hora da estimativa. Não confundir estimativas EPS/receitas com simples recomendações Buy/Sell ou preços-alvo.


## V0.5 — Bloomberg como fonte de consenso para validação

A fonte identificada pelo utilizador é a **Bloomberg**. O catálogo `fontes_empresas.csv` e as mensagens Telegram incluem agora a referência `bloomberg.com/markets/stocks` e, para ações dos EUA com símbolo reconhecido, os comandos do **Bloomberg Terminal** `TICKER US Equity EE`, `EEB` e `EEO`. Para mercados fora dos EUA o ticker Bloomberg não é inferido.

**Estado de integração:** `bloomberg_consensus_status=NAO_LIGADO_API`. Não existe ligação autorizada nem licença de dados Bloomberg configurada. O Botija **não recolhe nem inventa números Bloomberg** e não utiliza scraping de páginas protegidas. Mantém a Finnhub como fonte de estimativas operacionais, explicitamente marcada nos registos. Os links Bloomberg servem para conferência manual.

Para importar automaticamente estimativas Bloomberg ponto-no-tempo (antes dos relatórios) no Railway será necessário determinar o produto, a licença, a API autorizada, as permissões e os identificadores da empresa. Uma conta de leitura no site público pode não fornecer este acesso. Termos: https://professional.bloomberg.com/products/data/data-license/ e documentação da oferta: https://professional.bloomberg.com/products/data/enterprise-catalog/cofi/.

**Controlo de risco:** as operações são exclusivamente fictícias, sem garantia de direção de mercado nem de perda máxima. Não mudar automaticamente a Finnhub para Bloomberg sem dados verificáveis.

## V0.6 — avaliação dos resultados de cada 10 posições

O modo fictício cria automaticamente um relatório no Telegram depois de cada **10 posições fechadas**, sem contar as ainda abertas. Mostra vitórias, derrotas, neutras, taxa de acerto, P&L líquido do lote em USDC, média por posição, taxas estimadas, lucro/prejuízo realizado acumulado e saldo disponível. A notificação é persistida em SQLite e não é duplicada depois de reiniciar o serviço. Não transforma a soma de percentagens das posições na rentabilidade global da carteira.

A **Bloomberg gratuita** permanece apenas como referência manual: não fornece ao Botija uma ligação de estimativas Bloomberg autorizada. A estratégia automatizada depende do acesso da chave Finnhub às estimativas EPS/receitas e dos dados reais que a API disponibilizar; em caso de ausência de dados, não abre posições novas. Para a SEC, configurar `SEC_USER_AGENT` com nome do robô e um endereço de contacto válido do responsável. É essencial validar que as estimativas e resultados têm a mesma definição contabilística e que a publicação oficial ocorreu antes de considerar qualquer operação.


## V0.7 — cobertura automática de empresas HIP-3 e auditoria de todas as oportunidades

**Sem ordens reais: só pesquisa, alertas e paper trading.** A descoberta dos contratos é dinâmica e consulta todas as DEX HIP-3 que responderem à API pública da Hyperliquid. O mesmo ticker pode existir em várias DEX, por isso o bot acompanha os contratos separadamente, mas não abre duas posições fictícias baseadas no mesmo relatório financeiro da mesma empresa.

### Identificação de ativos

- `mercados_hip3.csv` lista os contratos descobertos da Hyperliquid em cada ronda.
- `cobertura_hip3.csv` classifica cada um como **ação EUA**, **ação internacional**, **índice/ETF/matéria-prima/FX**, **especial/pré-IPO** ou **não identificado**, e mostra a justificação e a possibilidade de operações em papel. Mercados desconhecidos não são descartados do inventário.
- Empresas dos EUA: reconhecimento pelo diretório de símbolos Nasdaq Trader (ticker e classe de instrumento). Esta correspondência não garante equivalência económica do perp à ação.
- Empresas internacionais: catálogo de referências, com mapeamentos locais **sujeitos a validação pelo nome e ticker devolvidos pela Finnhub**. Sem correspondência, ficam sob observação mas **sem operações fictícias baseadas em estimativas associadas por palpite**.
- As ações de empresas privadas/pré-IPO, os ETF, índices, câmbios e matérias-primas não entram na estratégia de comparações EPS/receitas de empresas cotadas.

### Calendário e oportunidades

- O calendário Finnhub tenta incluir os mercados internacionais e usa o calendário EUA quando o primeiro não é autorizado/disponível. Atualização pretendida a cada **15 minutos** (conforme API e plano).
- Guarda previsões de EPS e receitas **antes do dia previsto para o anúncio**. Se não existir estimativa ponto-no-tempo, não há nova operação. Compara os resultados efetivos que a Finnhub disponibiliza; a comparação **ainda não reconcilia integralmente os números com o texto do comunicado oficial**. A SEC só é consultada com `SEC_USER_AGENT` válido e nem todos os sites têm RSS.
- Compara o EPS e as receitas, procura surpresas na mesma direção e verifica o livro de ordens atual da Hyperliquid. Uma reação de mercado contrária ao resultado continua a ser possível.
- O ficheiro `alertas.csv` guarda o último estado de cada empresa coberta. A tabela SQLite `paper_opportunities` guarda a primeira observação e o motivo atual de entrada/rejeição de cada evento. Os dados ficam no volume `/data`.
- O ficheiro `estado_botija.json` apresenta total de contratos, empresas reconhecidas, internacionais validadas, contratos sem identificação, DEX com erros, eventos previstos hoje e nos próximos sete dias, e estados dos sinais.
- O Telegram envia resumos diários e um relatório após cada grupo de 10 operações fictícias fechadas. A velocidade de consulta e cobertura dependem dos fornecedores; não garante detetar cada notícia instantaneamente.
- Se várias DEX tiverem o mesmo ticker/resultado, a simulação tenta primeiro o contrato com maior volume observado e segue para outro se falhar algum filtro, sem duplicar o mesmo evento.

### Opções

```dotenv
FINNHUB_INTERNATIONAL=1
EARNINGS_CACHE_MIN=15
OFFICIAL_PER_CYCLE=12
SCAN_INTERVAL_MIN=15
PAPER_ENABLED=1
PAPER_POLL_SECONDS=30
LEVERAGE_EXAMPLE=1
STOP_PCT=3
TAKE_PCT=3
RISK_PCT=0.5
PAPER_MAX_OPEN=4
```

As notificações e a simulação dependem de a API Finnhub devolver resultados comparáveis. **Não existe garantia de qualquer número mínimo de oportunidades, rentabilidade, nem perda máxima de 3%.** A execução real da estratégia não foi ativada e não é objetivo desta fase.


## V0.8 — calendário por empresa, janelas BMO/AMC e vigilância da publicação

O caso da AMD em 3 de novembro de 2026 é **um exemplo**, não o horário dos outros títulos. Cada empresa tem o seu dia, período de publicação (antes da abertura / depois do fecho / durante a sessão), hora efetiva de comunicado e, separadamente, hora da conferência. O horário exato deve ser confirmado junto do emissor e é diferente da hora da conferência.

- Para cada empresa reconhecida no calendário da Finnhub, o alerta de resultados futuros mostra a **janela indicativa e o código de sessão**, nunca uma hora de publicação inventada.
- **Empresas cotadas nos EUA**: se o calendário indicar `bmo` (antes da abertura), `amc` (depois do fecho) ou `dmh` (durante a sessão), converte e verifica as janelas em `America/New_York`, considerando mudança de hora legal. Indicativos: BMO 05:00–09:30, AMC 16:00–20:30, DMH 09:30–16:00, sempre horário de Nova Iorque; **não significam que a empresa publique a uma dessas horas específicas**.
- Durante a janela, a verificação de novos resultados na Finnhub acelera por defeito para **120 segundos**, apenas quando há uma empresa americana que o Botija reconheceu na Hyperliquid e que está prevista para divulgar naquele dia. Fora dessas janelas, a ronda completa continua de 15 em 15 minutos. Uma resposta com valores reais novos desencadeia imediatamente uma nova análise dos contratos.
- `first_observed_results` na cache guarda a **primeira hora em que o Botija recebeu EPS e receitas reais da Finnhub**, em UTC. **Não prova** a hora em que a empresa publicou o comunicado e pode ocorrer vários minutos depois. O Telegram distingue essa hora da hora oficial.
- Para empresas internacionais, a bolsa e o fuso de publicação exigem confirmação; não aplicamos erradamente as janelas horárias de Nova Iorque. Continuam sob observação no ciclo normal.
- **A conferência de resultados e o guidance não são interpretados automaticamente por esta versão.** O monitor de fontes oficiais deteta alguns comunicados/feeds quando disponíveis, mas não permite prometer identificação em segundos.
- A regra de observar 15–30 minutos depois da próxima abertura **aplica-se às ações em bolsa**; o contrato perpétuo HIP-3 pode negociar num horário diferente. A estratégia de 5–10 minutos precisa de uma fonte de anúncios em tempo real com carimbo da publicação comprovado, preços minuto-a-minuto, teste de atrasos de API, spreads, taxas e funding; nada disso está garantido pelo calendário gratuito.

Configuração:

```dotenv
EARNINGS_FAST_POLL_SECONDS=120
SCAN_INTERVAL_MIN=15
PAPER_POLL_SECONDS=30
```

Não se prometem resultados na primeira janela de 5–10 minutos nem lucro. Todas as entradas são fictícias.


## V0.9 — Bloomberg gratuita: consulta manual prioritária (sem API)

A fonte de pesquisa financeira preferida é **Bloomberg.com**, exclusivamente para consulta humana de notícias, opiniões e informação que esteja disponível ao utilizador. Os alertas, o ficheiro `fontes_empresas.csv`, o ficheiro `alertas.csv` e `estado_botija.json` identificam expressamente a Bloomberg como referência **manual**, e a Finnhub como fonte de estimativas **automáticas**. O Botija **não afirma ter dados Bloomberg** quando os números provêm da Finnhub.

A versão gratuita da Bloomberg **não oferece à conta atual uma API de consenso/earnings com carimbo da publicação e latência garantida**. Os termos de Bloomberg.com proíbem bots/scraping automatizados sem consentimento prévio: https://www.bloomberg.com/notices/tos. Por isso, o bot **não faz scraping da Bloomberg**, nem interpreta notícias/RSS da Bloomberg como estimativas EPS/receitas ou carimbo oficial do comunicado. Os links de Bloomberg Markets e RSS são apenas para leitura do utilizador.

Para uma integração automática Bloomberg no futuro, é necessário contratar e validar direitos de acesso e utilização do produto adequado (como Data License/serviço de notícias autorizado), cobertura de empresas e requisitos de atualização/latência: https://professional.bloomberg.com/products/data/data-license/. Alguns dados Bloomberg Financials & Estimates Point-in-Time têm atualização diária, por isso uma licença não garante por si só sinais nos primeiros 5–10 minutos.

**A decisão existente do paper trading não muda:** usa as estimativas da Finnhub congeladas antes da data de publicação e dados reais que a API reporta, sujeitos a filtros. A hora de deteção da Finnhub **não** é assumida como hora do comunicado. Não se executam ordens reais.


## V1.0 — três comparações, evidência oficial e auditoria de atraso

**Indicadores:** (1) EPS real vs consenso congelado antes da data de divulgação, (2) receitas reais vs consenso prévio e (3) previsão futura da empresa ("guidance") vs consenso PRÉVIO do MESMO período, métrica e unidade. Cada diferença é `(real - esperado) / abs(esperado) * 100`. As diferenças EPS/receitas disponibilizadas pela Finnhub são automáticas conforme a conta.

**Limitação verificável:** a API Finnhub `/calendar/earnings` **não tem campo de guidance**; RSS e notícias geralmente não incluem números padronizados. Não são inventadas previsões nem valores reais. A terceira comparação só fica preenchida quando o operador fornece dados corretamente identificados em `DATA_DIR/guidance_verificado.json`. É um registo *estruturado para conferência*, **não** uma importação automática da Bloomberg, nem uma garantia de que o conteúdo do link foi confrontado com o JSON. Pode ser necessário extrair estes números manualmente do comunicado da empresa e dos analistas. Sem esses dados, o relatório imprime `SEM_GUIDANCE_VALIDADO`.

Formato do ficheiro de guidance (substituir os valores demonstrativos, **NÃO os utilizar em negociações**):

```json
{
  "EXEMPLO:2026-12-10": {
    "metric": "revenue",
    "period": "2027-Q1",
    "unit": "USD_BILLIONS",
    "consensus": 10.0,
    "actual": 10.4,
    "consensus_captured_at": "2026-12-09T15:00:00+00:00",
    "source_url": "https://investor.example.com/earnings-release",
    "source_published_at": "2026-12-10T21:15:00+00:00"
  }
}
```

As chaves são `TICKER:AAAA-MM-DD`. Em produção deve usar **ticker real e URL de comunicado real**, mantendo o ficheiro no volume persistente do Railway (/data). Nunca usar exemplos como dados reais; não colocar dados de licenças restritas num repositório público. A data `consensus_captured_at` tem de ser anterior ao dia de divulgação; `period` deve representar precisamente o trimestre/ano do guidance da empresa; a unidade deve coincidir. É uma validação estrutural, não uma verificação automática do conteúdo da página.

**Provas públicas:** para comunicados de resultados detetados por RSS de um domínio da empresa, guarda-se o `pubDate` declarado; para 8-K com Item 2.02 na SEC, guarda-se a hora de aceitação da SEC, se disponibilizada. O horário declarado por estas fontes **não prova o primeiro instante em que os resultados ficaram públicos**, e os comunicados SEC podem surgir depois do site da empresa. `primeira_deteccao_finnhub_utc`, `publicacao_declarada_pela_fonte_utc`, `atraso_deteccao_minutos` e URL do documento são exportados para `alertas.csv` e mostrados nos alertas, quando disponíveis. Sem evidência ou cronologia válida, imprime "não apurado", nunca uma hora fabricada. A detecção RSS/SEC é atualmente rotativa, não instantânea.

**Paper trading:**
- Por defeito só aceita uma entrada até 10 minutos depois da PRIMEIRA DETEÇÃO pela Finnhub (`PAPER_REQUIRE_RECENT_DETECTION=1`; `PAPER_MAX_DETECTION_AGE_MIN=10`). **Este limite mede o tempo desde a API e NÃO a distância até à hora da notícia**. Uma publicação recebida tarde pode gerar entrada tardia; não há garantia de execução na janela inicial do evento.
- Guidance estruturado VALIDADO que contradiga a direção EPS+receitas bloqueia a entrada virtual. Com guidance em falta, continua em modo exploratório EPS+receitas e indica explicitamente que o terceiro fator falta. Para exigir os 3 indicadores em todas as entradas fictícias, definir `PAPER_REQUIRE_GUIDANCE=1`, mas sem dados estruturados de guidance isto bloqueará as entradas.
- Para exigir a existência de prova de RSS/SEC antes da simulação, definir `PAPER_REQUIRE_OFFICIAL=1`. O valor por defeito é 0 para não bloquear a recolha de dados do paper trading, dado que a confirmação SEC/RSS é rotativa e pode atrasar. O estado da prova aparece sempre nos CSV.
- **Nunca há ordens reais.** Cuidado com spread, slippage, funding, discrepância entre ativos HIP-3 e ações e desfasamento entre publicação e atualização dos preços.


## V1.1 — catálogo auditável de fontes para todas as empresas HIP-3 identificadas

O Botija inventaria os contratos HIP-3 existentes a cada ronda. Para cada **empresa identificada**, mesmo que apareça em várias DEX, exporta **uma linha** em `DATA_DIR/catalogo_fontes_empresas.csv`. O ficheiro distingue `PAGINA_RESULTADOS_IR_CONFIRMADA`, `FEED_EMPRESARIAL_LOCALIZADO_IR_NAO_CONFIRMADA`, `SITE_EMPRESA_IDENTIFICADO_IR_PENDENTE` e `FONTE_DIRETA_POR_IDENTIFICAR`. Inclui uma zona horária indicativa da bolsa, regulação pública correspondente, ligação aos comunicados e referência de onde consultar consenso dos analistas. O estado também aparece em `estado_botija.json > catalogo_fontes`.

Páginas **individualmente confirmadas** no momento da implementação: AMD (https://ir.amd.com/financial-information/financial-results), NVIDIA (https://investor.nvidia.com/financial-info/financial-reports/) e Apple (https://investor.apple.com/investor-relations/default.aspx). Os demais sites empresariais obtidos do perfil Finnhub **NÃO são tratados como páginas de resultados verificadas**. Para empresas fora dos EUA, são incluídos reguladores indicativos (HKEXnews/Hong Kong, OpenDART/Coreia do Sul, TDnet/Japão), mas **não há integração automática com essas APIs** por enquanto.

**Aviso:** links oficiais verificados não equivalem a descarregar/interpretar automaticamente os ficheiros. Continua por realizar a extração controlada de HTML/PDF/XBRL com normalização GAAP vs non-GAAP, período fiscal, moeda e intervalo de guidance. **Não existe fonte única que disponibilize gratuitamente os relatórios de todos os emissores e os consensos ponto-no-tempo de todos os analistas.** É proibido inventar as páginas ou as previsões em falta. A Bloomberg continua sem API ligada; a Finnhub requer cobertura e permissões do plano. Para anúncios nos primeiros 5–10 minutos, é necessária vigilância de fonte diretamente comprovada para cada empresa e medição real da latência.
