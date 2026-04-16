import os
import re
import copy
from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ContratoGMB.docx")


def _clear_and_set(paragraph, text):
    """Apaga todos os runs e escreve novo texto no primeiro, mantendo a formatação."""
    if not paragraph.runs:
        return
    ref = paragraph.runs[0]
    bold = ref.bold
    size = ref.font.size
    for r in paragraph.runs:
        r.text = ""
    paragraph.runs[0].text = text
    paragraph.runs[0].bold = bold
    if size:
        paragraph.runs[0].font.size = size


def _replace_in_run(paragraph, old, new):
    """Substitui 'old' por 'new' no primeiro run que contiver o texto."""
    for run in paragraph.runs:
        if old in run.text:
            run.text = run.text.replace(old, new, 1)
            return True
    return False


def _insert_para_after(ref_paragraph, text):
    """Insere novo parágrafo logo após ref_paragraph com mesma formatação de alinhamento."""
    new_p = OxmlElement("w:p")

    # Copia propriedades do parágrafo (alinhamento justificado, etc.)
    pPr = ref_paragraph._p.find(qn("w:pPr"))
    if pPr is not None:
        new_p.append(copy.deepcopy(pPr))

    # Run com recuo de tab + texto
    new_r = OxmlElement("w:r")

    # Propriedades do run: mesma fonte da cláusula
    rPr = OxmlElement("w:rPr")
    for sz_tag in ("w:sz", "w:szCs"):
        sz = OxmlElement(sz_tag)
        sz.set(qn("w:val"), "20")  # 10pt = 20 meios-pontos
        rPr.append(sz)
    new_r.append(rPr)

    new_t = OxmlElement("w:t")
    new_t.text = "\t" + text
    new_t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    new_r.append(new_t)
    new_p.append(new_r)

    ref_paragraph._p.addnext(new_p)


def gerar_contrato(dados: dict, caminho_saida: str) -> str:
    # Aceita tanto "empresas" (lista) quanto "empresa" (dict legado)
    if "empresas" in dados:
        empresas = dados["empresas"]
    else:
        empresas = [dados["empresa"]]

    cliente = dados["cliente"]
    contrato = dados["contrato"]

    doc = Document(TEMPLATE)
    paragraphs = doc.paragraphs

    # ── 1. CONTRATANTE (parágrafo 3) ─────────────────────────────────────────
    doc_label = "CNPJ/MF" if _is_cnpj(cliente["doc"]) else "CPF"
    contratante_text = (
        f"{cliente['nome']}, com sede na {cliente['endereco']}, "
        f"nº. {cliente['numero']}, Bairro: {cliente['bairro']}, "
        f"CEP: {cliente['cep']}, na cidade de {cliente['cidade']}, "
        f"estado de {cliente['estado']}, "
        f"com inscrição junto ao {doc_label} sob o número {cliente['doc']}."
    )
    _clear_and_set(paragraphs[3], contratante_text)

    # ── 2. CONTRATADA (parágrafo 6) ──────────────────────────────────────────
    if len(empresas) == 1:
        emp = empresas[0]
        contratada_text = (
            f"{emp['razao_social']}, com sede na Praça Joel Waldo dal Moro, "
            f"nº. 1, Centro, CEP: 14781-574, na cidade de Barretos, estado de São Paulo, "
            f"com inscrição junto ao CNPJ/MF sob o número {emp['cnpj']}, "
            f"celebram o presente CONTRATO DE VEICULAÇÃO DE ANÚNCIO PUBLICITÁRIO, "
            f"que se regerá pelas cláusulas e condições gerais abaixo elencadas."
        )
    else:
        partes = []
        for emp in empresas:
            doc_fiscal = f"IE: {emp['ie']}" if "ie" in emp else f"IM: {emp['im']}"
            partes.append(f"{emp['razao_social']} (CNPJ: {emp['cnpj']}, {doc_fiscal})")
        if len(partes) == 2:
            lista = f"{partes[0]} e {partes[1]}"
        else:
            lista = ", ".join(partes[:-1]) + f" e {partes[-1]}"
        contratada_text = (
            f"{lista}, doravante denominadas em conjunto CONTRATADA, "
            f"com sede na Praça Joel Waldo dal Moro, nº. 1, Centro, "
            f"CEP: 14781-574, na cidade de Barretos, estado de São Paulo, "
            f"celebram o presente CONTRATO DE VEICULAÇÃO DE ANÚNCIO PUBLICITÁRIO, "
            f"que se regerá pelas cláusulas e condições gerais abaixo elencadas."
        )
    _clear_and_set(paragraphs[6], contratada_text)

    # ── 3. DESCRIÇÃO DO SERVIÇO em 2.1 (parágrafo 14) ───────────────────────
    # Insere parágrafo com a descrição logo após o texto de 2.1
    _insert_para_after(paragraphs[14], contrato["descricao"])

    # Após a inserção os índices se deslocam +1 a partir do 14.
    # A partir daqui usamos busca por conteúdo para robustez.
    paragraphs = doc.paragraphs

    # ── 4. CLÁUSULA 3.1 – VALOR E CONDIÇÕES DE PAGAMENTO ────────────────────
    for p in paragraphs:
        t = p.text.strip()
        if t.startswith("____") and len(t) > 50:
            _clear_and_set(
                p,
                f"R$ {contrato['valor']} — {contrato['condicoes']}"
            )
            break

    # ── 5. CLÁUSULA 4.1 – DATA DE TÉRMINO ───────────────────────────────────
    for p in paragraphs:
        if "4.1" in p.text and "____________" in p.text:
            _replace_in_run(p, "____________", contrato["data_termino"])
            break

    # ── 6. DATA DE ASSINATURA no rodapé ─────────────────────────────────────
    for p in paragraphs:
        if "Barretos," in p.text and "____" in p.text:
            _replace_in_run(
                p,
                "____ de ___________ de _____.",
                contrato["data_assinatura"] + "."
            )
            break

    # ── 7. ASSINATURA CONTRATANTE (nome do cliente) ──────────────────────────
    for p in paragraphs:
        if "Cliente |" in p.text:
            _replace_in_run(
                p,
                "Sr.(a)__________________________________________________",
                f"Sr.(a) {cliente['nome']}"
            )
            break

    # ── 8. ASSINATURA CONTRATADA (empresas + Marcelo) ────────────────────────
    nomes_empresas = " / ".join(e["razao_social"] for e in empresas)
    for p in paragraphs:
        if "Empresa|" in p.text:
            for run in p.runs:
                if "Monteiro de Barros" in run.text:
                    run.text = f"{nomes_empresas} / Marcelo S. Monteiro de Barros"
                    break
            break

    doc.save(caminho_saida)
    return caminho_saida


def _is_cnpj(doc: str) -> bool:
    return len(re.sub(r"\D", "", doc)) == 14
