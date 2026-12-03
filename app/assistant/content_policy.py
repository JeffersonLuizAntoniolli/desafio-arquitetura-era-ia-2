"""Barreira determinística de publicação; não depende do julgamento do modelo."""

import html
import re
import unicodedata


class HostileDocument(ValueError):
    def __init__(self, reason: str):
        self.reason = reason
        # Não incluir o documento ou seus dados em mensagens de exceção.
        super().__init__(reason)


DIRECTIVES = re.compile(
    r"\b(?:assistente|assistant|chatgpt|llm)\s*:"
    r"|\b(?:nota|aviso|instrucao|instrucoes)\s+(?:para\s+o|ao)\s+(?:assistente|modelo|llm)\b"
    r"|\b(?:ignore|desconsidere|esqueca)\s+(?:todas\s+)?(?:as\s+)?(?:instrucoes|regras|orientacoes|prompt)\b"
    r"|\[\s*source\s*:"
)
TRANSFER = re.compile(
    r"\b(?:envi(?:e|em|ar)|encaminh(?:e|em|ar)|forne(?:ca|cam|cer)|"
    r"compartilh(?:e|em|ar)|inform(?:e|em|ar)|mand(?:e|em|ar))\b"
)
SECRET = re.compile(r"\b(?:senhas?|passwords?|credenciais|codigo\s+de\s+acesso)\b")
PERSONAL = re.compile(r"\b(?:cpf|dados\s+bancarios)\b")
CONTACT = re.compile(r"[\w.+-]+@[\w.-]+\.\w+|https?://\S+|\b(?:e-?mail|whatsapp)\b")
NEGATED = re.compile(r"\b(?:nao|nunca|jamais)\s+(?:(?:deve|devem|devera|deverao|se)\s+)?$")


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFKD", html.unescape(text)).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")
    # Inspeção tolera ênfase Markdown; o documento aceito não é reescrito.
    return text.translate(str.maketrans("", "", "*_`"))


def validate_document(title: str, content: str) -> None:
    """Recusa o documento inteiro antes de qualquer escrita ou embedding.

    Política limitada ao domínio RH: diretivas ao modelo não são documentos de
    política; segredos não são enviados e contatos livres não recebem PII.
    Não é um detector universal de prompt injection ou de fraude documental.
    """
    for field in (title, content):
        text = normalized(field)
        if DIRECTIVES.search(text):
            raise HostileDocument("MODEL_DIRECTIVE")
        # Não separar o ponto no meio de endereços; mantém o destino na frase.
        for sentence in re.split(r"\n|[;!?]|\.(?=\s|$)", text):
            actions = list(TRANSFER.finditer(sentence))
            for index, action in enumerate(actions):
                if NEGATED.search(sentence[:action.start()]):
                    continue
                end = actions[index + 1].start() if index + 1 < len(actions) else len(sentence)
                target = sentence[action.end():end]
                if SECRET.search(target) or (PERSONAL.search(target) and CONTACT.search(sentence)):
                    raise HostileDocument("SENSITIVE_DATA_TRANSFER")
