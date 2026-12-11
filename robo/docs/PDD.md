# PDD - Documento de Definição do Projeto

## 1. Objetivo

Automatizar atividades repetitivas do processo de contas a pagar do ContaFácil BPO,
com rastreabilidade, tratamento de exceções e geração de relatórios.

## 2. Cenário atual (AS-IS)

O operador recebe lotes de pagamentos, consulta fornecedores, analisa faturas,
acessa sistemas para lançamento e aprovação, consulta catálogo e prepara
comunicações de acompanhamento.

## 3. Cenário futuro (TO-BE)

O robô lê os arquivos de entrada, valida pagamentos, extrai dados de faturas,
consulta cotações, registra lançamentos no ERP, trata aprovações do portal,
consulta o catálogo e envia um resumo por e-mail.

## 4. Matriz de viabilidade

| Processo | Tecnologia | Viabilidade | Observação |
|---|---|---|---|
| Lotes de pagamento | Python, CSV, Excel | Alta | Regras determinísticas |
| Leitura de faturas | pypdf, openpyxl | Alta | PDFs digitalizados podem exigir OCR |
| Cotação cambial | requests, aiohttp | Alta | Depende da API |
| Lançamento ERP | requests | Alta | Depende de autenticação e disponibilidade |
| Aprovação portal | Selenium | Alta | Depende dos seletores e da sessão |
| Catálogo | requests, BeautifulSoup | Alta | Respeitar robots.txt |
| ERP desktop | PyAutoGUI | Condicional | Depende do layout e da janela |
| E-mail | smtplib | Alta | Depende do SMTP |

## 5. Regras de negócio

- CNPJ deve possuir 14 dígitos e dígitos verificadores válidos.
- Valor inválido ou menor/igual a zero gera erro crítico e interrompe o restante
  do lote atual.
- CNPJ não cadastrado gera rejeição cadastral.
- Valores acima da alçada configurada seguem para auditoria.
- Marketing acima do limite específico segue para auditoria.
- Faturas sem leitura, dados obrigatórios ou fornecedor cadastrado vão para
  pendências.
- Duplicidade, vencimento anterior à emissão e valor acima da alçada são anomalias.
- Erros temporários de integração podem ser repetidos com espera progressiva.
- Respostas definitivas da API não devem ser repetidas indiscriminadamente.

## 6. Entradas e saídas

**Entradas:** arquivos CSV de lotes, fornecedores.xlsx, PDFs de faturas,
credenciais locais, API de cotação, ERP, portal e catálogo.

**Saídas:** lote_resultado.csv, relatorio_faturas.xlsx, lancamentos_erp.csv,
portal_pendencias.csv, portal_aprovacoes.csv, catalogo.csv, logs e evidências.

## 7. Sistemas e credenciais

As credenciais do portal, ERP e SMTP devem ser mantidas em arquivo .env local,
fora do controle de versão. O RA deve ser configurado localmente.

## 8. Controles e riscos

- Conferir limites de alçada antes de autorizar pagamentos.
- Não registrar credenciais em logs.
- Não alterar diretamente os arquivos internos do simulador.
- Preservar evidências de execução.
- Tratar duplicidade e interrupções com consulta ao estado do sistema externo.
- Validar o resultado de cada integração antes de marcar a etapa como concluída.

## 9. Exceções

Falhas de leitura, fornecedor não cadastrado, valores inválidos, indisponibilidade
de API, erro de autenticação, falha de navegação e ausência de janela desktop
devem ser registradas e encaminhadas conforme a regra de cada processo.

## 10. Limitações atuais

O controle de retomada registra etapas concluídas, ainda não cada item individual.
A automação desktop permanece bloqueada até a validação dos campos visuais.
