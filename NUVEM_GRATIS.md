# Como Rodar 24h na Nuvem Grátis (GitHub Actions)

Você **não precisa deixar o computador ligado** nem cadastrar cartão de crédito.  
O **GitHub Actions** executa o robô automaticamente **a cada 30 minutos, 24h por dia**, direto nos servidores do GitHub.

> **Custo:**
> - **Repositório Público:** 100% grátis e **minutos ilimitados** *(seus dados do Telegram ficam ocultos nos GitHub Secrets, ninguém vê seu token nem seu grupo)*.
> - **Repositório Privado:** 2.000 minutos grátis/mês. Rodando a cada 30 min (~1.440 execuções/mês de ~30s cada), cabe dentro da cota gratuita mensal.

---

## Passo 1 — Ajustar seus filtros no painel local (opcional, mas recomendado)

1. Abra o painel local clicando em **`iniciar.bat`** no seu PC.
2. Ajuste seus filtros na aba **🎯 Filtros de Interesse** e escolha quais imobiliárias quer ativas na aba **🌐 Imobiliárias & Sites**.
3. Clique em **💾 Salvar Filtros**. Isso já atualiza automaticamente o arquivo **`config.json`** da pasta do projeto (sem colocar sua senha/token do Telegram nele).
4. Também aproveite a aba **✈️ Telegram & Agenda** para descobrir o **`Chat ID`** do seu grupo com o botão **🔎 Detectar Grupo** e testar o envio!

---

## Passo 2 — Subir o projeto para o GitHub (sem precisar usar terminal)

1. Crie uma conta gratuita em [github.com](https://github.com) (caso ainda não tenha).
2. Clique em **New repository** (Novo repositório), dê um nome como `maringa-imoveis-bot`, escolha **Public** (ilimitado grátis) ou **Private** e clique em **Create repository**.
3. Na tela do repositório vazio, clique em **"uploading an existing file"** (ou use o **GitHub Desktop**, que é ainda mais fácil para atualizar depois).
4. Arraste para lá os arquivos da pasta `maringa-imoveis-bot` **exceto** as pastas `.venv` e `data`:
   - pasta `app/`
   - pasta `web/`
   - pasta `cloud_state/`
   - pasta `.github/` *(importante: contém o agendamento de 30 em 30 min!)*
   - arquivos `cloud_run.py`, `config.json`, `requirements.txt`, `run.py`, `.gitignore`, `README.md`
5. Clique em **Commit changes**.

> **Dica fácil para Windows:** Se instalar o [GitHub Desktop](https://desktop.github.com), basta selecionar a pasta `maringa-imoveis-bot` — ele já ignora `.venv` e `data` automaticamente graças ao `.gitignore`, e sempre que você mudar um filtro no painel web, basta clicar em **Commit** → **Push**!

---

## Passo 3 — Cadastrar o Token e o Grupo de forma segura (Secrets)

1. No seu repositório no GitHub, clique na aba **Settings** (Configurações).
2. No menu esquerdo, clique em **Secrets and variables** → **Actions**.
3. Clique em **New repository secret** e crie os dois segredos abaixo:
   - Nome: `TELEGRAM_BOT_TOKEN` → Valor: o token gerado pelo `@BotFather`
   - Nome: `TELEGRAM_CHAT_ID` → Valor: o ID do seu grupo (ex: `-1001234567890`)

---

## Passo 4 — Ativar e testar na hora!

1. Clique na aba **Actions** do seu repositório no GitHub.
2. Se aparecer um aviso de permissões, clique em **I understand my workflows, go ahead and enable them**.
3. No menu esquerdo, clique em **Monitor Imóveis Maringá-PR**.
4. Clique em **Run workflow** (botão azul à direita):
   - **Primeira vez (dica):** se quiser **não** receber os imóveis antigos e só receber anúncios **novos** a partir de agora, marque **`seed_only`** e clique em **Run workflow**.
   - Se quiser já ver até 10 anúncios chegando agora no seu grupo para testar, deixe tudo desmarcado e clique em **Run workflow**!

Pronto! A partir daí, o robô vai rodar **a cada 30 minutos automaticamente na nuvem**, 24h por dia, mesmo com o seu computador completamente desligado.

---

## Como mudar os filtros depois?

Você tem duas formas super fáceis:
1. **Pelo painel web no PC:** abra o `iniciar.bat`, mude os filtros, clique em **💾 Salvar Filtros** e clique em **📥 Baixar config.json** (ou faça Push pelo GitHub Desktop).
2. **Direto pelo celular no GitHub:** abra o arquivo `config.json` no site/app do GitHub, clique no ícone do lápis ✏️, altere preço/bairros/quartos e salve — na próxima execução de 30 minutos os novos filtros já estarão valendo!
