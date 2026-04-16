import os
import logging
import tempfile
from datetime import datetime
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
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

# ── /voltar: dica e mapeamento de perguntas anteriores ────────────────────────
_DICA = "\n\n_✏️ Para corrigir a resposta anterior, digite /voltar_"

# Mapeia estado_esperado → (estado_anterior, texto_a_reperguntar)
# None em texto_a_reperguntar = tratamento especial (teclado inline)
_PERGUNTAS = {
    CLIENTE_NOME: (
        MODO_EMPRESA,
        None,  # volta para seleção de empresa (inline)
    ),
    CLIENTE_ENDERECO: (
        CLIENTE_NOME,
        f"📝 *Nome / Razão Social do cliente:*{_DICA}",
    ),
    CLIENTE_NUMERO: (
        CLIENTE_ENDERECO,
        f"📍 *Logradouro* (rua, avenida, etc.):{_DICA}",
    ),
    CLIENTE_BAIRRO: (
        CLIENTE_NUMERO,
        f"🔢 *Número:*{_DICA}",
    ),
    CLIENTE_CEP: (
        CLIENTE_BAIRRO,
        f"🏘️ *Bairro:*{_DICA}",
    ),
    CLIENTE_CIDADE: (
        CLIENTE_CEP,
        f"📮 *CEP* (apenas números ou com traço):{_DICA}",
    ),
    CLIENTE_ESTADO: (
        CLIENTE_CIDADE,
        f"🏙️ *Cidade:*{_DICA}",
    ),
    CLIENTE_DOC: (
        CLIENTE_ESTADO,
        f"🗺️ *Estado* (sigla, ex: SP):{_DICA}",
    ),
    DESCRICAO: (
        CLIENTE_DOC,
        f"🪪 *CPF ou CNPJ do cliente:*{_DICA}",
    ),
    VALOR: (
        DESCRICAO,
        f"📣 *Descrição dos serviços de publicidade*\n\n"
        f"Descreva o que será veiculado (programas, horários, formatos, etc.):{_DICA}",
    ),
    CONDICOES: (
        VALOR,
        f"💰 *Valor total do contrato* (ex: 3.500,00):{_DICA}",
    ),
    DATA_TERMINO: (
        CONDICOES,
        f"🗓️ *Condições de pagamento*\n\n"
        f"Ex: 3 parcelas mensais de R$ 1.166,67, vencendo todo dia 10:{_DICA}",
    ),
    DATA_ASSINATURA: (
        DATA_TERMINO,
        f"📅 *Data de término do contrato*\n\nEx: 31 de dezembro de 2026:{_DICA}",
    ),
    CONFIRMAR: (
        DATA_ASSINATURA,
        None,  # volta para data de assinatura (texto especial)
    ),
}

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

_ROTULOS = {
    "1": "Rádio Barretos — JP News / Colina FM",
    "2": "Rádio Independente — Band / Rede Vida",
    "3": "Sistema Barretense — JP FM",
    "4": "Jornal O Diário de Barretos",
    "5": "Em Vista Outdoor",
}


# ── Teclados inline ────────────────────────────────────────────────────────────
def _kb_modo():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("1 empresa", callback_data="modo_s")],
        [InlineKeyboardButton("2 ou mais empresas", callback_data="modo_m")],
    ])


def _kb_empresas(excluir: set = None):
    excluir = excluir or set()
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(_ROTULOS[k], callback_data=f"emp_{k}")]
        for k in EMPRESAS if k not in excluir
    ])


def _kb_multi_empresas(selecionadas: set):
    botoes = [
        [InlineKeyboardButton(_ROTULOS[k], callback_data=f"mais_{k}")]
        for k in EMPRESAS if k not in selecionadas
    ]
    botoes.append([InlineKeyboardButton("✅ Concluir seleção", callback_data="mais_ok")])
    return InlineKeyboardMarkup(botoes)


def _kb_confirmar():
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Confirmar", callback_data="conf_s"),
        InlineKeyboardButton("❌ Cancelar", callback_data="conf_n"),
    ]])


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
        logger.warning(f"Arquivo {AUTH_FILE} não encontrado.")
    return ids


def _data_hoje() -> str:
    meses = ["", "janeiro", "fevereiro", "março", "abril", "maio", "junho",
             "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
    hoje = datetime.now()
    return f"{hoje.day} de {meses[hoje.month]} de {hoje.year}"


# ── Autorização ────────────────────────────────────────────────────────────────
async def verificar_autorizacao(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user is None:
        raise ApplicationHandlerStop

    # /meuid é aberto a todos
    if update.message and update.message.text:
        cmd = update.message.text.strip().split()[0].split("@")[0]
        if cmd == "/meuid":
            return

    if user.id not in USUARIOS_AUTORIZADOS:
        msg = update.effective_message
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


# ── /novo e /novocontrato ──────────────────────────────────────────────────────
async def novo_contrato(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "📋 *Novo Contrato*\n\n"
        "O contrato envolve quantas empresas do grupo?",
        parse_mode="Markdown",
        reply_markup=_kb_modo(),
    )
    return MODO_EMPRESA


# ── /voltar e /corrigir ────────────────────────────────────────────────────────
async def voltar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    estado_esperado = context.user_data.get("estado_esperado")

    if estado_esperado not in _PERGUNTAS:
        await update.message.reply_text(
            "Não há nada para corrigir. Use /novo para iniciar um contrato."
        )
        return ConversationHandler.END

    estado_anterior, pergunta = _PERGUNTAS[estado_esperado]

    # Voltando para seleção de empresa (estados com teclado inline)
    if estado_anterior == MODO_EMPRESA:
        context.user_data.pop("empresas", None)
        context.user_data.pop("empresas_keys", None)
        context.user_data.pop("modo_multi", None)
        context.user_data["estado_esperado"] = MODO_EMPRESA
        await update.message.reply_text(
            "↩️ *Voltando à seleção de empresa...*\n\n"
            "O contrato envolve quantas empresas do grupo?",
            parse_mode="Markdown",
            reply_markup=_kb_modo(),
        )
        return MODO_EMPRESA

    # Voltando para data de assinatura (caso especial saindo de CONFIRMAR)
    if estado_esperado == CONFIRMAR:
        hoje = _data_hoje()
        context.user_data["estado_esperado"] = CONFIRMAR
        await update.message.reply_text(
            f"↩️ *Corrigindo data de assinatura...*\n\n"
            f"✍️ *Data de assinatura*\n\n"
            f"Digite a data ou pressione Enter para usar hoje ({hoje}):{_DICA}",
            parse_mode="Markdown",
        )
        return DATA_ASSINATURA

    # Caso geral: re-pergunta o campo anterior
    context.user_data["estado_esperado"] = estado_anterior
    await update.message.reply_text(
        f"↩️ *Corrigindo...*\n\n{pergunta}",
        parse_mode="Markdown",
    )
    return estado_anterior


# ── Seleção de empresas (inline) ───────────────────────────────────────────────
async def receber_modo_empresa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    modo_multi = query.data == "modo_m"
    context.user_data["modo_multi"] = modo_multi

    prompt = "Selecione a *primeira* empresa:" if modo_multi else "Selecione a empresa:"
    await query.edit_message_text(
        prompt, parse_mode="Markdown", reply_markup=_kb_empresas()
    )
    return EMPRESA


async def receber_empresa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    k = query.data.split("_")[1]
    modo_multi = context.user_data.get("modo_multi", False)

    if not modo_multi:
        context.user_data["empresas"] = [EMPRESAS[k]]
        context.user_data["estado_esperado"] = CLIENTE_NOME
        await query.edit_message_text(
            f"✅ *{EMPRESAS[k]['razao_social']}*\n\n"
            f"📝 *Nome / Razão Social do cliente:*{_DICA}",
            parse_mode="Markdown",
        )
        return CLIENTE_NOME

    selecionadas = {k}
    context.user_data["empresas_keys"] = selecionadas
    nomes = "\n".join(f"• {_ROTULOS[x]}" for x in sorted(selecionadas))
    await query.edit_message_text(
        f"✅ *Selecionadas:*\n{nomes}\n\nAdicione outra empresa ou conclua:",
        parse_mode="Markdown",
        reply_markup=_kb_multi_empresas(selecionadas),
    )
    return MAIS_EMPRESAS


async def receber_mais_empresas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    selecionadas: set = context.user_data.get("empresas_keys", set())

    if query.data == "mais_ok":
        context.user_data["empresas"] = [EMPRESAS[k] for k in sorted(selecionadas)]
        nomes = "\n".join(f"• {_ROTULOS[x]}" for x in sorted(selecionadas))
        context.user_data["estado_esperado"] = CLIENTE_NOME
        await query.edit_message_text(
            f"✅ *Empresas confirmadas:*\n{nomes}\n\n"
            f"📝 *Nome / Razão Social do cliente:*{_DICA}",
            parse_mode="Markdown",
        )
        return CLIENTE_NOME

    k = query.data.split("_")[1]
    if k in selecionadas:
        await query.answer("Esta empresa já foi selecionada.", show_alert=True)
        return MAIS_EMPRESAS

    selecionadas.add(k)
    context.user_data["empresas_keys"] = selecionadas
    nomes = "\n".join(f"• {_ROTULOS[x]}" for x in sorted(selecionadas))

    if len(selecionadas) == len(EMPRESAS):
        context.user_data["empresas"] = [EMPRESAS[x] for x in sorted(selecionadas)]
        context.user_data["estado_esperado"] = CLIENTE_NOME
        await query.edit_message_text(
            f"✅ *Todas as empresas selecionadas:*\n{nomes}\n\n"
            f"📝 *Nome / Razão Social do cliente:*{_DICA}",
            parse_mode="Markdown",
        )
        return CLIENTE_NOME

    await query.edit_message_text(
        f"✅ *Selecionadas:*\n{nomes}\n\nAdicione outra empresa ou conclua:",
        parse_mode="Markdown",
        reply_markup=_kb_multi_empresas(selecionadas),
    )
    return MAIS_EMPRESAS


# ── Coleta de dados do cliente ─────────────────────────────────────────────────
async def receber_cliente_nome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.setdefault("cliente", {})["nome"] = update.message.text.strip()
    context.user_data["estado_esperado"] = CLIENTE_ENDERECO
    await update.message.reply_text(
        f"📍 *Logradouro* (rua, avenida, etc.):{_DICA}", parse_mode="Markdown"
    )
    return CLIENTE_ENDERECO


async def receber_cliente_endereco(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["endereco"] = update.message.text.strip()
    context.user_data["estado_esperado"] = CLIENTE_NUMERO
    await update.message.reply_text(f"🔢 *Número:*{_DICA}", parse_mode="Markdown")
    return CLIENTE_NUMERO


async def receber_cliente_numero(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["numero"] = update.message.text.strip()
    context.user_data["estado_esperado"] = CLIENTE_BAIRRO
    await update.message.reply_text(f"🏘️ *Bairro:*{_DICA}", parse_mode="Markdown")
    return CLIENTE_BAIRRO


async def receber_cliente_bairro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["bairro"] = update.message.text.strip()
    context.user_data["estado_esperado"] = CLIENTE_CEP
    await update.message.reply_text(
        f"📮 *CEP* (apenas números ou com traço):{_DICA}", parse_mode="Markdown"
    )
    return CLIENTE_CEP


async def receber_cliente_cep(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["cep"] = update.message.text.strip()
    context.user_data["estado_esperado"] = CLIENTE_CIDADE
    await update.message.reply_text(f"🏙️ *Cidade:*{_DICA}", parse_mode="Markdown")
    return CLIENTE_CIDADE


async def receber_cliente_cidade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["cidade"] = update.message.text.strip()
    context.user_data["estado_esperado"] = CLIENTE_ESTADO
    await update.message.reply_text(
        f"🗺️ *Estado* (sigla, ex: SP):{_DICA}", parse_mode="Markdown"
    )
    return CLIENTE_ESTADO


async def receber_cliente_estado(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["estado"] = update.message.text.strip().upper()
    context.user_data["estado_esperado"] = CLIENTE_DOC
    await update.message.reply_text(
        f"🪪 *CPF ou CNPJ do cliente:*{_DICA}", parse_mode="Markdown"
    )
    return CLIENTE_DOC


async def receber_cliente_doc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["cliente"]["doc"] = update.message.text.strip()
    context.user_data["estado_esperado"] = DESCRICAO
    await update.message.reply_text(
        f"📣 *Descrição dos serviços de publicidade*\n\n"
        f"Descreva o que será veiculado (programas, horários, formatos, etc.):{_DICA}",
        parse_mode="Markdown",
    )
    return DESCRICAO


# ── Coleta de dados do contrato ────────────────────────────────────────────────
async def receber_descricao(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.setdefault("contrato", {})["descricao"] = update.message.text.strip()
    context.user_data["estado_esperado"] = VALOR
    await update.message.reply_text(
        f"💰 *Valor total do contrato* (ex: 3.500,00):{_DICA}", parse_mode="Markdown"
    )
    return VALOR


async def receber_valor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["contrato"]["valor"] = update.message.text.strip()
    context.user_data["estado_esperado"] = CONDICOES
    await update.message.reply_text(
        f"🗓️ *Condições de pagamento*\n\n"
        f"Ex: 3 parcelas mensais de R$ 1.166,67, vencendo todo dia 10:{_DICA}",
        parse_mode="Markdown",
    )
    return CONDICOES


async def receber_condicoes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["contrato"]["condicoes"] = update.message.text.strip()
    context.user_data["estado_esperado"] = DATA_TERMINO
    await update.message.reply_text(
        f"📅 *Data de término do contrato*\n\nEx: 31 de dezembro de 2026:{_DICA}",
        parse_mode="Markdown",
    )
    return DATA_TERMINO


async def receber_data_termino(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["contrato"]["data_termino"] = update.message.text.strip()
    hoje = _data_hoje()
    context.user_data["estado_esperado"] = DATA_ASSINATURA
    await update.message.reply_text(
        f"✍️ *Data de assinatura*\n\n"
        f"Digite a data ou pressione Enter para usar hoje ({hoje}):{_DICA}",
        parse_mode="Markdown",
    )
    return DATA_ASSINATURA


async def receber_data_assinatura(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text.strip()
    context.user_data["contrato"]["data_assinatura"] = texto if texto else _data_hoje()
    context.user_data["estado_esperado"] = CONFIRMAR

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
        "Deseja gerar o contrato?\n\n"
        "_/voltar para corrigir a data de assinatura_"
    )
    await update.message.reply_text(
        resumo, parse_mode="Markdown", reply_markup=_kb_confirmar()
    )
    return CONFIRMAR


# ── Confirmação (inline) ───────────────────────────────────────────────────────
async def confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "conf_n":
        await query.edit_message_text(
            "❌ Contrato cancelado. Use /novo para começar novamente."
        )
        context.user_data.clear()
        return ConversationHandler.END

    await query.edit_message_text("⏳ Gerando contrato, aguarde...")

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
                await query.message.reply_document(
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
            await query.message.reply_text(
                f"❌ Erro ao gerar o contrato: {e}\n\nTente novamente com /novo."
            )

    context.user_data.clear()
    return ConversationHandler.END


async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "❌ Operação cancelada. Use /novo para iniciar um novo contrato."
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

    # Grupo -1: bloqueia usuários não autorizados antes de qualquer handler
    app.add_handler(TypeHandler(Update, verificar_autorizacao), group=-1)

    app.add_handler(CommandHandler("meuid", meu_id))
    app.add_handler(CommandHandler("start", start))

    conv = ConversationHandler(
        # /novo e /novocontrato iniciam o fluxo — a PRIMEIRA pergunta é sempre a quantidade de empresas
        entry_points=[CommandHandler(["novo", "novocontrato"], novo_contrato)],
        per_message=False,
        states={
            MODO_EMPRESA:     [CallbackQueryHandler(receber_modo_empresa, pattern="^modo_")],
            EMPRESA:          [CallbackQueryHandler(receber_empresa, pattern="^emp_")],
            MAIS_EMPRESAS:    [CallbackQueryHandler(receber_mais_empresas, pattern="^mais_")],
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
            CONFIRMAR:        [CallbackQueryHandler(confirmar, pattern="^conf_")],
        },
        fallbacks=[
            CommandHandler(["voltar", "corrigir"], voltar),
            CommandHandler("cancelar", cancelar),
        ],
        allow_reentry=True,
    )

    app.add_handler(conv)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, mensagem_inesperada))

    logger.info("Bot iniciado. Pressione Ctrl+C para encerrar.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
