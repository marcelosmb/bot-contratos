import os
import logging
import tempfile
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    TypeHandler,
    filters,
)
from dotenv import load_dotenv
from gerar_contrato import gerar_contrato

load_dotenv()
TOKEN = os.getenv("TELEGRAM_TOKEN")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

AUTH_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "usuarios_autorizados.txt")
USUARIOS_AUTORIZADOS: set = set()

# ── Estados da conversa ────────────────────────────────────────────────────────
(
    MODO_EMPRESA,
    EMPRESA,
    MAIS_EMPRESAS,
    CLIENTE_NOME,
    CLIENTE_ENDERECO,
    CLIENTE_NUMERO,
    CLIENTE_BAIRRO,
    CLIENTE_CEP,
    CLIENTE_CIDADE,
    CLIENTE_ESTADO,
    CLIENTE_DOC,
    DESCRICAO,
    VALOR,
    CONDICOES,
    DATA_TERMINO,
    DATA_ASSINATURA,
    CONFIRMAR,
) = range(17)

# ── Dados das empresas ─────────────────────────────────────────────────────────
EMPRESAS = {
    "1": {
        "razao_social": "RÁDIO BARRETOS LTDA EPP",
        "marcas": "Jovem Pan News Barretos e Colina FM",
        "cnpj": "44.771.137/0001-15",
        "ie": "204.056.493-115",
    },
    "2": {
        "razao_social": "RÁDIO INDEPENDENTE DE BARRETOS LTDA",
        "marcas": "Band FM, Rede Vida FM, Independente O Diário FM",
        "cnpj": "44.776.706/0001-15",
        "ie": "204.056.980-117",
    },
    "3": {
        "razao_social": "SISTEMA BARRETENSE COM. CULTURA LTDA",
        "marcas": "Jovem Pan FM Barretos",
        "cnpj": "55.014.666/0001-90",
        "ie": "204.056.331-115",
    },
    "4": {
        "razao_social": "JORNAL O DIÁRIO DE BARRETOS LTDA",
        "marcas": "Jornal O Diário e O Diário On Line",
        "cnpj": "00.186.382/0001-90",
        "ie": "204.215.379.113",
    },
    "5": {
        "razao_social": "EM VISTA OUTDOOR LTDA",
        "marcas": "Em Vista",
        "cnpj": "19.442.543/0001-97",
        "im": "140106000020",
    },
}

_MENU_EMPRESAS = (
    "1 — Rádio Barretos (Jovem Pan News / Colina FM)\n"
    "2 — Rádio Independente (Band FM / Rede Vida / Independente O Diário)\n"
    "3 — Sistema Barretense (Jovem Pan FM Barretos)\n"
    "4 — Jornal O Diário de Barretos\n"
    "5 — Em Vista Outdoor"
)


# ── Utilitários ────────────────────────────────────────────────────────────────
def _carregar_autorizados() -> set:
    ids = set()
    try:
        with open(AUTH_FILE) as f:
            for line in f:
                line = line.strip()
                if line.isdigit():
                    ids.add(int(line))
        logger.info(f"{len(ids)} usuário(s) autorizado(s) carregado(s).")
    except FileNotFoundError:
        logger.warning(f"Arquivo {AUTH_FILE} não encontrado. Nenhum usuário autorizado.")
    return ids


def _data_hoje() -> str:
    meses = ["", "janeiro", "fevereiro", "março", "abril", "maio", "junho",
             "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
    hoje = datetime.now()
    return f"{hoje.day} de {meses[hoje.month]} de {hoje.year}"


def _teclado_modo():
    return ReplyKeyboardMarkup(
        [["Uma empresa", "Mais de uma empresa"]],
        one_time_keyboard=True,
        resize_keyboard=True,
    )


def _teclado_empresas(excluir: set = None):
    excluir = excluir or set()
    disponiveis = [k for k in EMPRESAS if k not in excluir]
    linhas = [disponiveis[i:i+3] for i in range(0, len(disponiveis), 3)]
    return ReplyKeyboardMarkup(linhas, one_time_keyboard=True, resize_keyboard=True)


def _teclado_multi_empresas(selecionadas: set):
    disponiveis = [k for k in EMPRESAS if k not in selecionadas]
    linhas = [disponiveis[i:i+3] for i in range(0, len(disponiveis), 3)]
    linhas.append(["✅ Concluir seleção"])
    return ReplyKeyboardMarkup(linhas, one_time_keyboard=True, resize_keyboard=True)


def _teclado_sim_nao():
    return ReplyKeyboardMarkup(
        [["✅ Confirmar", "❌ Cancelar"]],
        one_time_keyboard=True,
        resize_keyboard=True,
    )


# ── Autorização ────────────────────────────────────────────────────────────────
async def verificar_autorizacao(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Bloqueia qualquer update de usuários não autorizados antes de todos os outros handlers."""
    user = update.effective_user
    if user is None:
        raise ApplicationHandlerStop

    # /meuid é aberto a todos — qualquer um pode descobrir seu ID
    msg = update.effective_message
    if msg and msg.text:
        cmd = msg.text.strip().split()[0].split("@")[0]
        if cmd == "/meuid":
            return

    if user.id not in USUARIOS_AUTORIZADOS:
        if msg:
            await msg.reply_text(
                "Acesso não autorizado. Entre em contato com o administrador."
            )
        raise ApplicationHandlerStop


# ── /meuid ─────────────────────────────────────────────────────────────────────
async def meu_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await update.message.reply_text(
        f"🪪 Seu ID do Telegram: `{user.id}`\n"
        f"Nome: {user.full_name}\n\n"
        "Envie este número ao administrador para solicitar acesso.",
        parse_mode="Markdown",
    )


# ── /start ─────────────────────────────────────────────────────────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Olá! Sou o bot de contratos do *Grupo Monteiro de Barros*.\n\n"
        "Use /novo para iniciar um novo contrato.\n"
        "Use /cancelar a qualquer momento para interromper.",
        parse_mode="Markdown",
    )


# ── /novo ──────────────────────────────────────────────────────────────────────
async def novo_contrato(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "📋 *Novo Contrato*\n\n"
        "O contrato envolve quantas empresas do grupo?",
        parse_mode="Markdown",
        reply_markup=_teclado_modo(),
    )
    return MODO_EMPRESA


async def receber_modo_empresa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text.strip().lower()

    if "mais" in texto:
        context.user_data["modo_multi"] = True
        prompt = "Selecione a *primeira* empresa:\n\n" + _MENU_EMPRESAS
    elif "uma" in texto:
        context.user_data["modo_multi"] = False
        prompt = "Selecione a empresa:\n\n" + _MENU_EMPRESAS
    else:
        await update.message.reply_text(
            "Por favor, escolha uma das opções.", reply_markup=_teclado_modo()
        )
        return MODO_EMPRESA

    await update.message.reply_text(prompt, parse_mode="Markdown",
                                    reply_markup=_teclado_empresas())
    return EMPRESA


async def receber_empresa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    escolha = update.message.text.strip()
    modo_multi = context.user_data.get("modo_multi", False)

    if escolha not in EMPRESAS:
        await update.message.reply_text(
            "Por favor, escolha uma opção válida (1 a 5).",
            reply_markup=_teclado_empresas(),
        )
        return EMPRESA

    if not modo_multi:
        context.user_data["empresas"] = [EMPRESAS[escolha]]
        await update.message.reply_text(
            f"✅ Empresa: *{EMPRESAS[escolha]['razao_social']}*\n\n"
            "📝 *Nome / Razão Social do cliente:*",
            parse_mode="Markdown",
            reply_markup=ReplyKeyboardRemove(),
        )
        return CLIENTE_NOME

    # Modo multi: primeira seleção → vai para MAIS_EMPRESAS
    selecionadas = {escolha}
    context.user_data["empresas_keys"] = selecionadas
    nome = EMPRESAS[escolha]["razao_social"]
    await update.message.reply_text(
        f"✅ *Selecionadas:*\n• {nome}\n\n"
        "Adicione outra empresa ou conclua a seleção:",
        parse_mode="Markdown",
        reply_markup=_teclado_multi_empresas(selecionadas),
    )
    return MAIS_EMPRESAS


async def receber_mais_empresas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text.strip()
    selecionadas: set = context.user_data.get("empresas_keys", set())

    if texto == "✅ Concluir seleção":
        context.user_data["empresas"] = [EMPRESAS[k] for k in sorted(selecionadas)]
        nomes = "\n".join(f"• {EMPRESAS[k]['razao_social']}" for k in sorted(selecionadas))
        await update.message.reply_text(
            f"✅ *Empresas confirmadas:*\n{nomes}\n\n"
            "📝 *Nome / Razão Social do cliente:*",
            parse_mode="Markdown",
            reply_markup=ReplyKeyboardRemove(),
        )
        return CLIENTE_NOME

    if texto in EMPRESAS:
        if texto in selecionadas:
            await update.message.reply_text(
                "Esta empresa já está selecionada. Escolha outra ou conclua:",
                reply_markup=_teclado_multi_empresas(selecionadas),
            )
            return MAIS_EMPRESAS

        selecionadas.add(texto)
        context.user_data["empresas_keys"] = selecionadas
        nomes = "\n".join(f"• {EMPRESAS[k]['razao_social']}" for k in sorted(selecionadas))

        # Se todas foram selecionadas, avança direto
        if len(selecionadas) == len(EMPRESAS):
            context.user_data["empresas"] = [EMPRESAS[k] for k in sorted(selecionadas)]
            await update.message.reply_text(
                f"✅ *Todas as empresas selecionadas:*\n{nomes}\n\n"
                "📝 *Nome / Razão Social do cliente:*",
                parse_mode="Markdown",
                reply_markup=ReplyKeyboardRemove(),
            )
            return CLIENTE_NOME

        await update.message.reply_text(
            f"✅ *Selecionadas:*\n{nomes}\n\n"
            "Adicione outra empresa ou conclua a seleção:",
            parse_mode="Markdown",
            reply_markup=_teclado_multi_empresas(selecionadas),
        )
        return MAIS_EMPRESAS

    await update.message.reply_text(
        "Opção inválida. Selecione um número da lista ou conclua:",
        reply_markup=_teclado_multi_empresas(selecionadas),
    )
    return MAIS_EMPRESAS


# ── Dados do cliente ───────────────────────────────────────────────────────────
async def receber_cliente_nome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.setdefault("cliente", {})["nome"] = update.message.text.strip()
    await update.message.reply_text("📍 *Logradouro* (rua, avenida, etc.):", parse_mode="Markdown")
    return CLIENTE_ENDERECO


async def receber_cliente_endereco(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["endereco"] = update.message.text.strip()
    await update.message.reply_text("🔢 *Número:*", parse_mode="Markdown")
    return CLIENTE_NUMERO


async def receber_cliente_numero(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["numero"] = update.message.text.strip()
    await update.message.reply_text("🏘️ *Bairro:*", parse_mode="Markdown")
    return CLIENTE_BAIRRO


async def receber_cliente_bairro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["bairro"] = update.message.text.strip()
    await update.message.reply_text("📮 *CEP* (apenas números ou com traço):", parse_mode="Markdown")
    return CLIENTE_CEP


async def receber_cliente_cep(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["cep"] = update.message.text.strip()
    await update.message.reply_text("🏙️ *Cidade:*", parse_mode="Markdown")
    return CLIENTE_CIDADE


async def receber_cliente_cidade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["cidade"] = update.message.text.strip()
    await update.message.reply_text("🗺️ *Estado* (sigla, ex: SP):", parse_mode="Markdown")
    return CLIENTE_ESTADO


async def receber_cliente_estado(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["estado"] = update.message.text.strip().upper()
    await update.message.reply_text("🪪 *CPF ou CNPJ do cliente:*", parse_mode="Markdown")
    return CLIENTE_DOC


async def receber_cliente_doc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["doc"] = update.message.text.strip()
    await update.message.reply_text(
        "📣 *Descrição dos serviços de publicidade*\n\n"
        "Descreva o que será veiculado (programas, horários, formatos, etc.):",
        parse_mode="Markdown",
    )
    return DESCRICAO


# ── Dados do contrato ──────────────────────────────────────────────────────────
async def receber_descricao(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.setdefault("contrato", {})["descricao"] = update.message.text.strip()
    await update.message.reply_text(
        "💰 *Valor total do contrato* (ex: 3.500,00):", parse_mode="Markdown"
    )
    return VALOR


async def receber_valor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["contrato"]["valor"] = update.message.text.strip()
    await update.message.reply_text(
        "🗓️ *Condições de pagamento*\n\n"
        "Ex: 3 parcelas mensais de R$ 1.166,67, vencendo todo dia 10:",
        parse_mode="Markdown",
    )
    return CONDICOES


async def receber_condicoes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["contrato"]["condicoes"] = update.message.text.strip()
    await update.message.reply_text(
        "📅 *Data de término do contrato*\n\nEx: 31 de dezembro de 2026:",
        parse_mode="Markdown",
    )
    return DATA_TERMINO


async def receber_data_termino(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["contrato"]["data_termino"] = update.message.text.strip()
    hoje = _data_hoje()
    await update.message.reply_text(
        f"✍️ *Data de assinatura*\n\nDigite a data ou pressione Enter para usar hoje ({hoje}):",
        parse_mode="Markdown",
    )
    return DATA_ASSINATURA


async def receber_data_assinatura(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text.strip()
    context.user_data["contrato"]["data_assinatura"] = texto if texto else _data_hoje()

    emps = context.user_data["empresas"]
    cli = context.user_data["cliente"]
    con = context.user_data["contrato"]

    nomes_emps = "\n".join(f"   • {e['razao_social']}" for e in emps)
    marcas = ", ".join(e.get("marcas", "") for e in emps if e.get("marcas"))

    resumo = (
        "📋 *RESUMO DO CONTRATO*\n\n"
        f"🏢 *Empresa(s) Contratada(s):*\n{nomes_emps}\n"
        f"   _{marcas}_\n\n"
        f"👤 *Cliente:* {cli['nome']}\n"
        f"   {cli['endereco']}, nº {cli['numero']}, {cli['bairro']}\n"
        f"   CEP {cli['cep']} — {cli['cidade']}-{cli['estado']}\n"
        f"   CPF/CNPJ: {cli['doc']}\n\n"
        f"📣 *Serviço:*\n{con['descricao']}\n\n"
        f"💰 *Valor:* R$ {con['valor']}\n"
        f"💳 *Pagamento:* {con['condicoes']}\n\n"
        f"📅 *Vigência até:* {con['data_termino']}\n"
        f"✍️ *Assinatura:* {con['data_assinatura']}\n\n"
        "Deseja gerar o contrato?"
    )
    await update.message.reply_text(resumo, parse_mode="Markdown",
                                    reply_markup=_teclado_sim_nao())
    return CONFIRMAR


async def confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text.strip()

    if "Cancelar" in texto:
        await update.message.reply_text(
            "❌ Contrato cancelado. Use /novo para começar novamente.",
            reply_markup=ReplyKeyboardRemove(),
        )
        context.user_data.clear()
        return ConversationHandler.END

    if "Confirmar" not in texto:
        await update.message.reply_text(
            "Por favor, use os botões para confirmar ou cancelar.",
            reply_markup=_teclado_sim_nao(),
        )
        return CONFIRMAR

    await update.message.reply_text(
        "⏳ Gerando contrato, aguarde...", reply_markup=ReplyKeyboardRemove()
    )

    emps = context.user_data["empresas"]
    cli = context.user_data["cliente"]
    con = context.user_data["contrato"]

    nome_arquivo = (
        f"Contrato_{cli['nome'].replace(' ', '_')}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
    )
    nomes_emps = " + ".join(e["razao_social"] for e in emps)

    with tempfile.TemporaryDirectory() as tmpdir:
        caminho = os.path.join(tmpdir, nome_arquivo)
        try:
            gerar_contrato(
                dados={"empresas": emps, "cliente": cli, "contrato": con},
                caminho_saida=caminho,
            )
            with open(caminho, "rb") as f:
                await update.message.reply_document(
                    document=f,
                    filename=nome_arquivo,
                    caption=(
                        f"✅ Contrato gerado com sucesso!\n"
                        f"📄 {nomes_emps} × {cli['nome']}\n"
                        f"📅 Assinado em: {con['data_assinatura']}"
                    ),
                )
        except Exception as e:
            logger.exception("Erro ao gerar contrato")
            await update.message.reply_text(
                f"❌ Erro ao gerar o contrato: {e}\n\nTente novamente com /novo."
            )

    context.user_data.clear()
    return ConversationHandler.END


async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "❌ Operação cancelada. Use /novo para iniciar um novo contrato.",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ConversationHandler.END


async def mensagem_inesperada(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Use /novo para criar um contrato ou /cancelar para encerrar."
    )


def main():
    global USUARIOS_AUTORIZADOS

    if not TOKEN:
        raise ValueError("TELEGRAM_TOKEN não encontrado no arquivo .env")

    USUARIOS_AUTORIZADOS = _carregar_autorizados()

    app = Application.builder().token(TOKEN).build()

    # Grupo -1: intercepta TODOS os updates antes de qualquer handler
    app.add_handler(TypeHandler(Update, verificar_autorizacao), group=-1)

    # Handlers gerais
    app.add_handler(CommandHandler("meuid", meu_id))
    app.add_handler(CommandHandler("start", start))

    conv = ConversationHandler(
        entry_points=[CommandHandler("novo", novo_contrato)],
        states={
            MODO_EMPRESA:     [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_modo_empresa)],
            EMPRESA:          [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_empresa)],
            MAIS_EMPRESAS:    [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_mais_empresas)],
            CLIENTE_NOME:     [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_cliente_nome)],
            CLIENTE_ENDERECO: [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_cliente_endereco)],
            CLIENTE_NUMERO:   [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_cliente_numero)],
            CLIENTE_BAIRRO:   [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_cliente_bairro)],
            CLIENTE_CEP:      [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_cliente_cep)],
            CLIENTE_CIDADE:   [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_cliente_cidade)],
            CLIENTE_ESTADO:   [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_cliente_estado)],
            CLIENTE_DOC:      [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_cliente_doc)],
            DESCRICAO:        [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_descricao)],
            VALOR:            [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_valor)],
            CONDICOES:        [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_condicoes)],
            DATA_TERMINO:     [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_data_termino)],
            DATA_ASSINATURA:  [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_data_assinatura)],
            CONFIRMAR:        [MessageHandler(filters.TEXT & ~filters.COMMAND, confirmar)],
        },
        fallbacks=[CommandHandler("cancelar", cancelar)],
        allow_reentry=True,
    )

    app.add_handler(conv)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, mensagem_inesperada))

    logger.info("Bot iniciado. Pressione Ctrl+C para encerrar.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
