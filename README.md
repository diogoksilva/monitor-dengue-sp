# Monitor e previsão de dengue em São Paulo

Painel que acompanha as notificações semanais de dengue nos 645 municípios paulistas
e prevê as próximas 4 semanas, com faixa de incerteza. Atualiza sozinho toda semana
pelo GitHub Actions. Além do monitor, o painel traz uma aba de análise e explica cada
escolha de método.

**Acesse o painel:** https://dengue-sao-paulo.streamlit.app/

- **Dados:** [InfoDengue](https://info.dengue.mat.br) (Fiocruz/FGV), notificações semanais
  por município desde 2010, com dados de clima.
- **Ferramentas:** SQL (DuckDB), Python (pandas, scikit-learn), Streamlit e GitHub Actions.

## Principais conclusões da análise

Dados de 2010 a novembro de 2026, calculados em [`sql/04_analises.sql`](sql/04_analises.sql).
Taxas por 100 mil habitantes usam a população atual, para comparar os anos na mesma base.

1. **2024 foi a maior epidemia da série:** 3,9 milhões de notificações, 8.573 por 100 mil
   habitantes, o equivalente a 8,6% da população do estado. É 3,8 vezes o maior ano
   anterior (2015, com 2.244 por 100 mil). 2025 veio em seguida, com 4.462 por 100 mil.
2. **A dengue se concentra no fim do verão e no outono:** março e abril reúnem 46% das
   notificações do ano, e de fevereiro a maio, 75%. De junho a dezembro é baixa temporada,
   e a previsão de dezembro pega o início da subida.
3. **Números absolutos enganam:** a capital tem 26,5% da população do estado, mas sua fatia
   nas notificações variou de 4% (2020) a 32% (2024). Em anos de epidemia no interior, a
   capital quase some; em 2024, ela puxou o total. Comparar municípios por números absolutos
   mostraria só o tamanho das cidades, por isso o painel usa a taxa por 100 mil habitantes.
4. **Situação no fim de novembro de 2026:** a região de Araçatuba tem a maior taxa das
   últimas 4 semanas (237 por 100 mil) e é a única acima do mesmo período de 2025 (+16%).
   As demais regiões estão de 20% a 49% abaixo. Mesmo assim, o modelo prevê alta de cerca de
   26% no estado nas próximas 4 semanas, pela chegada da temporada. As maiores altas previstas
   estão no oeste paulista: Araçatuba (+82%), Presidente Prudente (+77%) e Marília (+54%),
   regiões que já têm as taxas mais altas. A aba de análise do painel recalcula estes números
   a cada atualização.

A tabela de regiões do painel pode ser vista nas 11 regiões intermediárias do IBGE ou nas
53 regiões imediatas, mais detalhadas, para acompanhar cada parte do estado.

## O problema: as últimas semanas sempre parecem cair

Uma notificação de dengue não entra no sistema no dia em que a pessoa adoece. Ele passa pelo
atendimento, pela notificação e pela digitação, e isso leva de dias a semanas. Por
isso, na data de qualquer consulta, as semanas mais recentes estão **incompletas**.

Na base de novembro de 2026, esta era a fração das notificações de cada semana que já estava
registrada (soma dos 645 municípios, calculada em [`sql/02_atraso.sql`](sql/02_atraso.sql)):

| Semana | Notificações já registradas |
|---|---|
| Mais recente | 31% |
| 1 semana antes | 78% |
| 2 semanas antes | 91% |
| 3 semanas antes | 95% |
| 4 a 7 semanas antes | 97% a 99,6% |

Quem olha os números crus vê uma queda forte na última semana, mas essa queda não
existe: as notificações que faltam ainda vão chegar. Um modelo de previsão alimentado com
esses números aprende a mesma ilusão e prevê queda justamente quando a epidemia pode
estar subindo.

### Como o projeto trata isso

1. **No painel e na previsão:** as notificações das semanas recentes são substituídas pela
   estimativa corrigida que o próprio InfoDengue calcula para cada município
   (`casos_est`). Quando ela falta, as notificações registradas são divididas pela fração
   esperada da tabela acima.
2. **No teste do modelo (backtest):** a API devolve só a versão atual dos dados, já
   consolidada, e não o que estava registrado em cada data do passado. Testar o modelo
   nesses dados daria um resultado bom demais. Por isso o atraso é **simulado**: para
   cada semana do passado em que a previsão "teria sido feita", os casos das 8 semanas
   anteriores são sorteados (distribuição binomial) na proporção da tabela acima.
   Como as estimativas antigas do InfoDengue não estão disponíveis, o teste usa só a
   correção pela tabela, mais simples que a usada em produção. O resultado do teste
   é, portanto, conservador.
3. **Daqui para a frente:** cada atualização semanal guarda uma "foto" das últimas 12
   semanas em [`data/snapshots/`](data/snapshots). Com o tempo, essas fotos mostram como
   os números de uma mesma semana mudaram conforme os atrasos chegaram, e permitem
   conferir a simulação com dados reais. As previsões de cada semana também ficam
   guardadas em [`data/previsoes_arquivo/`](data/previsoes_arquivo), para medir o acerto
   real da previsão.

## Resultados do backtest (2023 a 2026)

Para cada semana de 2023 a novembro de 2026, o modelo foi treinado só com dados
anteriores e previu as 4 semanas seguintes. Foram comparados três cenários de entrada
e uma referência simples, a **persistência** ("as próximas semanas repetem a última").

**Erro no total semanal do estado** (erro percentual mediano, menor é melhor):

| Previsão feita com antecedência de | 1 semana | 2 semanas | 3 semanas | 4 semanas |
|---|---|---|---|---|
| Modelo ignorando o atraso | 63% | 64% | 65% | 66% |
| **Modelo corrigindo o atraso** | **8,6%** | **13%** | **18%** | **22%** |
| Modelo com dados completos (ideal, impossível na prática) | 8,9% | 13% | 18% | 22% |
| Persistência corrigindo o atraso | 10% | 17% | 22% | 29% |

**Erro por município e semana** (erro absoluto médio em log(1 + casos), menor é melhor):

| Antecedência | Ignorando o atraso | Corrigindo o atraso | Dados completos | Persistência, corrigindo |
|---|---|---|---|---|
| 1 semana | 0,66 | **0,43** | 0,35 | 0,49 |
| 2 semanas | 0,69 | **0,48** | 0,41 | 0,55 |
| 3 semanas | 0,73 | **0,53** | 0,46 | 0,61 |
| 4 semanas | 0,77 | **0,57** | 0,50 | 0,67 |

**Faixa de 80%:** com a correção, o número real ficou dentro da faixa prevista em 82% a
83% dos casos (o esperado é 80%). Ignorando o atraso, só em 60% a 65%: o modelo erra
e ainda parece confiante.

**O que os números mostram:**
- Ignorar o atraso faz a previsão do total do estado errar por volta de 2/3, sempre
  para baixo.
- A correção recupera quase todo o desempenho que se teria com dados completos.
- O modelo vence a persistência em todos os horizontes, e a vantagem cresce quanto
  mais distante a previsão.

## Limitações

- **Picos excepcionais:** na epidemia recorde de 2024, a previsão ficou abaixo do pico
  e indicou a queda antes da hora (veja o gráfico de teste no painel). Modelos treinados
  com o histórico têm dificuldade com eventos maiores que tudo o que já viram.
- **Perfil de atraso único:** o teste aplica a mesma tabela de atraso a todos os
  municípios e a todos os anos. Na prática, o atraso varia entre cidades e piora em
  epidemias, quando o sistema fica sobrecarregado.
- **Municípios pequenos:** com poucos casos, a variação semana a semana é grande e as
  taxas por 100 mil habitantes oscilam muito. O ranking do painel considera só
  municípios com 20 mil habitantes ou mais.
- **Regionalização:** o painel usa as regiões do IBGE. A vigilância estadual trabalha com os
  17 Departamentos Regionais de Saúde (DRS), mas não há uma tabela oficial em formato de
  dados ligando cada município à sua DRS; incluí-las é um próximo passo.
- **Notificação não é caso confirmado:** os dados contam notificações (casos suspeitos).
  Parte delas é descartada depois da investigação, e muitas infecções nem chegam a ser
  notificadas. O número oficial de casos prováveis é menor que o de notificações.

## Como funciona

```
InfoDengue (API)  ──►  src/coleta.py      645 municípios, semanas desde 2010
                         │
                         ▼
                   sql/01_casos.sql       série semanal tratada (DuckDB)
                   sql/02_atraso.sql      perfil do atraso de notificação
                   sql/03_variaveis.sql   variáveis do modelo, para produção e backtest
                   sql/04_analises.sql    tabelas da aba de análise
                         │
                         ▼
                   src/modelo.py          gradient boosting por horizonte:
                                          quantis 10/50/90% e média (taxa Poisson)
                         │
          ┌──────────────┴──────────────┐
          ▼                             ▼
   src/backtest.py               src/previsao.py   (toda semana, GitHub Actions)
   teste 2023-2026                     │
                                       ▼
                                 src/app.py  ──►  painel no Streamlit
```

## Escolhas e porquês

- **Notificações, não casos confirmados.** A classificação de cada notificação (provável ou
  descartada) leva semanas ou meses: em Campinas, nas semanas recentes, quase todas as
  notificações ainda contam como prováveis, mas em 2024 só cerca de 80% continuaram assim
  depois da investigação. As notificações são o sinal mais rápido e o mesmo que o
  InfoDengue usa nos alertas, por isso o projeto prevê notificações.
- **Taxa por 100 mil habitantes.** Em números absolutos, as cidades grandes sempre aparecem
  no topo só porque têm mais gente: a capital, sozinha, tem 26,5% da população do estado.
  Dividir pela população e multiplicar por 100 mil põe os 645 municípios na mesma escala:
  1.000 notificações numa semana são uma epidemia numa cidade de 30 mil habitantes e uma
  semana tranquila em São Paulo. É a base usada pelo Ministério da Saúde e pelo InfoDengue.
- **Escala logarítmica no modelo.** Epidemias crescem de forma multiplicativa e as contagens
  vão de 0 a dezenas de milhares. Em log(1 + x), ir de 10 para 20 pesa o mesmo que ir de
  1.000 para 2.000, e o modelo aprende o ritmo de crescimento, não o tamanho da cidade.
- **Um modelo para todos os municípios.** Com variáveis relativas (log e taxa), cidades
  pequenas, com poucos dados, aprendem com o padrão das grandes.
- **Variáveis:** notificações das últimas semanas, médias de 4 e 8 semanas, tendência,
  mesma época do ano anterior, temperatura, umidade, clima favorável ao mosquito e época
  do ano, todas calculadas em SQL ([`sql/03_variaveis.sql`](sql/03_variaveis.sql)).
- **Mediana e faixa de 80%** por regressão quantílica, para cada município. Uma previsão
  sem incerteza engana; o backtest confirmou a calibração da faixa.
- **Média para somar municípios.** Com contagens pequenas, a mediana fica abaixo da média, e
  a soma das medianas de 645 municípios subestimava o total do estado. O total usa um
  modelo da média que prevê a taxa por 100 mil habitantes (perda Poisson ponderada pela
  população). Prever a contagem direto fazia o modelo extrapolar sem limite nas maiores
  cidades.
- **Faixa do total do estado.** Quantis não podem ser somados entre municípios, então a
  faixa do estado vem dos erros observados no backtest.
- **Faixas fixas no mapa**, em notificações por 100 mil habitantes por semana, e não
  quintis: quando a dengue sobe, o mapa escurece; com quintis, ele pareceria igual em
  qualquer época.
- **Ranking só com municípios de 20 mil habitantes ou mais.** Numa cidade de 2 mil
  habitantes, 5 notificações já viram 250 por 100 mil; o corte evita um ranking dominado
  por esse ruído.
- **Resultados reprodutíveis.** As linhas que saem do DuckDB são ordenadas antes do treino,
  porque o modelo separa parte dos dados para validação conforme a ordem; sem isso, cada
  execução dava uma previsão um pouco diferente.

## Estrutura

```
monitor-dengue-sp/
├── .github/workflows/atualizar.yml   atualização semanal automática
├── sql/                              transformações em SQL (DuckDB)
├── src/
│   ├── config.py      caminhos, fontes e parâmetros
│   ├── coleta.py      download da API do InfoDengue e fotos semanais
│   ├── banco.py       executa os arquivos SQL
│   ├── modelo.py      modelo de previsão
│   ├── backtest.py    teste com atraso simulado
│   ├── previsao.py    pipeline semanal
│   └── app.py         painel Streamlit
├── tests/             testes da correção e da simulação do atraso
└── data/
    ├── processed/          arquivos lidos pelo painel
    ├── snapshots/          fotos semanais das semanas recentes
    └── previsoes_arquivo/  previsões de cada semana, para conferência futura
```

## Como rodar

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python -m src.coleta --completo   # baixa o histórico (cerca de 1 minuto)
python -m src.backtest            # teste 2023-2026 (cerca de 4 minutos)
python -m src.previsao --sem-coleta
python -m unittest discover -s tests -t .
streamlit run src/app.py
```

## Fonte e créditos

Dados do [InfoDengue](https://info.dengue.mat.br), sistema de alerta de arboviroses
mantido pela Fiocruz e pela FGV, a partir das notificações do SINAN e de dados de clima.
Malha municipal do IBGE.

## Licença

MIT.
