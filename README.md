# Monitor de Imóveis Maringá-PR → Telegram

Automação em Python com **painel web local** para monitorar portais agregadores e as principais imobiliárias de **Maringá-PR**, filtrar apenas os anúncios configurados como interessantes e enviá-los automaticamente (com foto, detalhes e link) em um grupo do **Telegram**.

## Fontes de Maringá-PR incluídas

- **Chaves na Mão** (agregador com milhares de anúncios de diversas imobiliárias de Maringá)
- **Silvio Iwata Imóveis**
- **Lélo Imóveis**
- **Imobiliária Cidade Verde**
- **Massaru Imóveis** *(plataforma Sub100)*
- **Imobiliária Paiaguás** *(plataforma Sub100)*
- **Ideal Maringá Imóveis** *(plataforma Sub100)*
- **Imobiliária Sandri** *(plataforma Kenlo)*
- **Ingaville Imóveis** *(plataforma Kenlo)*
- **Extensível pelo painel web:** você pode adicionar qualquer outra imobiliária de Maringá (suporte nativo para sites da rede Sub100, rede Kenlo e modo Genérico por URL).

## Como rodar 24h na nuvem grátis (sem deixar o PC ligado)

O projeto já vem pronto para rodar no **GitHub Actions** a cada **30 minutos, 24h por dia**, sem cartão de crédito.  
Veja o passo a passo completo em **[NUVEM_GRATIS.md](NUVEM_GRATIS.md)**.

## Como rodar localmente (painel web no seu PC)

1. Dê um duplo clique em **`iniciar.bat`** (ou rode no terminal):
   ```powershell
   .\.venv\Scripts\python.exe run.py
   ```
2. O painel abrirá automaticamente em **`http://127.0.0.1:8000`**.

## Como conectar seu grupo do Telegram (2 minutos)

1. No Telegram, fale com o **[@BotFather](https://t.me/BotFather)**, envie `/newbot`, siga os passos e copie o **Bot Token**.
2. Crie um grupo no Telegram (ou use um existente) e adicione o seu bot ao grupo.
3. Envie qualquer mensagem no grupo (ex: `/start`).
4. No painel web, abra a aba **✈️ Telegram & Agenda**:
   - Cole o **Bot Token**.
   - Clique em **🔎 Detectar Grupo** e selecione o seu grupo para preencher o `Chat ID` automaticamente.
   - Marque **Ativar envio automático**, clique em **💾 Salvar** e teste com **📨 Enviar Mensagem de Teste**.

## Dica antes de ativar o envio automático

1. Ajuste seus critérios na aba **🎯 Filtros de Interesse** (preço, bairros, quartos, área, palavras-chave).
2. Clique em **🧪 Testar Busca** no topo para ver os imóveis reais encontrados sem enviar nada no Telegram.
3. Se quiser começar a receber **apenas anúncios novos a partir de hoje**, clique em **✓ Marcar todos vistos** e depois ative o envio automático.
