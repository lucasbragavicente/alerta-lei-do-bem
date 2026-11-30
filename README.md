# Monitor de Lotes – Lei do Bem (MCTI)

Confere automaticamente a página inicial da Lei do Bem e a página de lotes do MCTI
e manda um e-mail quando aparece um lote novo. Roda de graça no GitHub Actions — não precisa de servidor.

- **Frequência:** a cada 30 min das 7h às 21h (seg–sex) e 2x por dia no fim de semana. Dá para mudar no `.github/workflows/monitor.yml`.
- **Primeira execução:** só registra os lotes que já existem (não manda e-mail em massa).
- **Bloqueio do site:** o gov.br às vezes mostra um CAPTCHA para robôs. O monitor tenta primeiro uma leitura simples e depois um navegador real. Se ficar bloqueado por 6 tentativas seguidas, ele te manda um e-mail avisando.

## Configuração (uns 10 minutos)

### 1. Repositório
O código já está neste repositório — nada a fazer.

### 2. Criar uma senha de app do Gmail (para enviar o e-mail)
1. A conta Google precisa ter verificação em 2 etapas ativada.
2. Acesse https://myaccount.google.com/apppasswords, crie uma senha com o nome "Monitor" e copie os 16 caracteres.

(Outlook/Hotmail ou outro provedor: use o SMTP dele em `SMTP_HOST` e `SMTP_PORT`.)

### 3. Cadastrar os segredos no GitHub
No repositório: **Settings → Secrets and variables → Actions → New repository secret**. Crie:

| Nome | Valor |
|---|---|
| `GMAIL_ADDRESS` | seu e-mail do Gmail que vai enviar |
| `GMAIL_APP_PASSWORD` | a senha de app de 16 caracteres |
| `RECIPIENT_EMAILS` | quem recebe (pode ser vários, separados por vírgula) |
| `SMTP_HOST` / `SMTP_PORT` | opcionais — só se não usar Gmail |

> Se você já cadastrou esses três secrets na versão antiga deste repositório, não precisa fazer nada neste passo.

### 4. Liberar permissão de escrita
**Settings → Actions → General → Workflow permissions → Read and write permissions → Save.**
(O monitor salva no `state.json` o que já viu.)

### 5. Testar
1. Aba **Actions** → **Monitor Lei do Bem** → **Run workflow** → marque **"Enviar só um e-mail de teste?"** → Run. Você deve receber o e-mail de teste.
2. Rode de novo **sem** marcar a opção. Abra o log do passo "Rodar monitor":
   - `[init] N itens registrados` → está lendo o site. 
   - `[erro] nenhuma página lida ... BlockedError` → o gov.br bloqueou o GitHub (veja abaixo).

## Se o gov.br bloquear o GitHub
Os servidores do GitHub são conhecidos e às vezes caem no CAPTCHA do gov.br. Alternativas, em ordem de facilidade:
1. **Rodar no seu computador**: `pip install -r requirements.txt && python -m playwright install chromium`, defina as variáveis de ambiente da tabela acima e agende `python monitor.py` no Agendador de Tarefas (Windows) ou cron (Mac/Linux). Um IP residencial raramente é bloqueado.
2. **Serviço de monitoramento pronto** (ex.: Visualping, Distill.io), apontando para a página de lotes — sem código.

## Observações
- "Ao vivo" de verdade não existe aqui: o site do MCTI não avisa ninguém quando publica. A forma possível é conferir com frequência (polling). 30 min é um bom equilíbrio; o mínimo do GitHub é 5 min, mas os horários agendados podem atrasar alguns minutos.
- Um lote novo é qualquer link novo cujo texto contenha "lote" na área de conteúdo das páginas. Se o MCTI mudar o padrão dos títulos, ajuste `KEYWORD` em `monitor.py`.
- O GitHub pausa workflows agendados depois de 60 dias sem atividade no repositório; como o monitor faz commit no `state.json` quando há novidade, de vez em quando confira a aba Actions.
