# Decisões técnicas do projeto

1. **Separação por módulos:** cada processo foi isolado em um módulo Python.
   Alternativa: concentrar tudo em um único arquivo. A separação facilita manutenção
   e identificação de falhas.

2. **CSV e Excel:** arquivos estruturados são tratados com pandas e openpyxl.
   Alternativa: manipulação manual de texto. As bibliotecas reduzem erros de leitura
   e escrita de planilhas.

3. **Automação web com Selenium:** permite interagir com páginas que exigem login
   e ações do navegador. Alternativa: somente requisições HTTP, que não substituem
   interações dinâmicas autenticadas.

4. **Estado local em JSON:** registra etapas concluídas para permitir retomada do
   fluxo. Alternativa: reexecutar sempre todos os processos. O estado local não
   substitui a confirmação de cada item nos sistemas externos.

# Limitações conhecidas e correções necessárias

1. **ERP desktop:** a identificação dos campos e coordenadas da tela ainda precisa
   ser validada no simulador. Por segurança, o módulo não digita dados até essa
   validação.

2. **Retomada por item:** o estado atual registra etapas completas, não cada
   pagamento ou fatura individual. Os módulos de ERP e portal ainda precisam
   persistir o resultado individual antes de garantir retomada granular.

3. **Portal:** seletores HTML e paginação dependem da estrutura real do simulador.
   Devem ser conferidos antes da execução de aprovações em produção.

4. **Catálogo:** os seletores de preço e promoção dependem do HTML disponibilizado.
   Uma mudança na página pode exigir atualização dos seletores.

5. **E-mail:** o envio depende do servidor SMTP e das credenciais configuradas
   localmente no arquivo .env.
