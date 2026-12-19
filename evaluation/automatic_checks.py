"""Contrôles objectifs et indices explicites : aucune note déduite de mots-clés."""
import ast
import re
import unicodedata


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def expected_elements(question):
    """Préférer une liste explicite ; sinon segmenter prudemment l'attendu libre.

    Les virgules entre guillemets ou dans du code entre parenthèses ne séparent
    pas les éléments. Cette segmentation textuelle n'est pas une analyse sémantique.
    """
    if question.get("expected_elements"):
        return list(question["expected_elements"])
    text = question["expected"]
    parts, buffer, quote, depth = [], [], None, 0
    for i, char in enumerate(text):
        if char in "\"'`":
            apostrophe = char == "'" and i > 0 and i + 1 < len(text) and text[i-1].isalpha() and text[i+1].isalpha()
            if not apostrophe:
                if quote == char:
                    quote = None
                elif quote is None:
                    quote = char
        if quote is None:
            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth = max(0, depth - 1)
            if char in ",;\n" and depth == 0:
                if "".join(buffer).strip():
                    parts.append("".join(buffer).strip())
                buffer = []
                continue
        buffer.append(char)
    if "".join(buffer).strip():
        parts.append("".join(buffer).strip())
    return parts or [text]


def check_answer(question, answer):
    """Les signaux aident le juge ; ils ne prouvent pas l'exactitude d'une réponse."""
    is_string = isinstance(answer, str)
    text = answer.strip() if is_string else ""
    minimum = question.get("min_length", 1)
    service_error = bool(re.match(
        r"^(?:Timeout Ollama\b|Connexion impossible\. Vérifiez|Modèle absent\. Lancez|"
        r"Erreur HTTP reçue\s*:|Ollama ou un intermédiaire a renvoyé|Le délai est dépassé\.)", text))
    formatting = {"is_string": is_string, "non_empty": bool(text), "length": len(text),
                  "min_length": minimum, "length_ok": len(text) >= minimum, "service_error": service_error}
    eligible = is_string and bool(text) and formatting["length_ok"] and not service_error
    signals = []
    if not eligible:
        signals.append({"code": "invalid_format", "message": "Réponse non évaluable : format, longueur ou erreur de service."})
    # Le parsing vérifie la syntaxe des blocs Python ; aucun code n'est exécuté.
    blocks = re.findall(r"```(?:python|py)\s*\n(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    syntax = []
    constructs = {"numeric_addition": False, "string_concatenation": False}
    for index, code in enumerate(blocks, 1):
        try:
            tree = ast.parse(code)
            syntax.append({"block": index, "valid": True})
            for node in ast.walk(tree):
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                    if isinstance(node.left, ast.Constant) and isinstance(node.right, ast.Constant):
                        types = (type(node.left.value), type(node.right.value))
                        constructs["numeric_addition"] |= all(t in (int, float) for t in types)
                        constructs["string_concatenation"] |= types == (str, str)
        except SyntaxError as exc:
            syntax.append({"block": index, "valid": False, "line": exc.lineno, "error": exc.msg})
            signals.append({"code": "python_syntax", "message": f"Bloc {index} : syntaxe invalide ou fragment incomplet."})

    mode = question["mode"]
    plain = re.sub(r"^[\s#>*_`-]+", "", text)
    exercise_heading = bool(re.match(r"(?:exercice|exercise|تمرين)\b\s*[*_`]*\s*[:：\d]", plain, re.IGNORECASE))
    explanation = bool(re.search(r"\b(?:parce que|signifie|permet|because|means|represents|est un|est une)\b|لأن|يعني", text, re.IGNORECASE))
    if mode == "Expliquer" and exercise_heading:
        signals.append({"code": "exercise_in_explanation", "message":
                        "Titre d'exercice en mode Expliquer ; vérifier si une véritable explication suit.",
                        "explanation_markers_observed": explanation})
    example = bool(blocks or re.search(r"`[^`]+`|par exemple|for example|مثال|\b\w+\s*=\s*[^=]", text, re.IGNORECASE))
    if mode == "Donner un exemple" and not example:
        signals.append({"code": "example_not_observed", "message": "Aucun marqueur d'exemple concret repéré ; à vérifier par le juge."})
    if mode == "Proposer un exercice" and re.search(r"(?:^|\n)\s*[#*_ ]*(?:solution|correction|الحل)\s*[:：]", text, re.IGNORECASE):
        signals.append({"code": "possible_solution", "message": "Une section de solution pourrait dévoiler la correction de l'exercice."})
    if mode == "Corriger" and not re.search(r"erreur|correct|return|error|fix|خطأ|تصحيح|صحيح", text, re.IGNORECASE):
        signals.append({"code": "correction_not_observed", "message": "Correction ou demande de tentative non repérée ; signal lexical non décisif."})

    stop = set("de des du le la les un une et ou a en au aux avec pour sur est sont que qui expliquer illustrer donner montrer fournir then the an of to and or with explain give show use".split())
    observed = set(re.findall(r"\w+", normalize(text)))
    coverage = []
    for element in expected_elements(question):
        terms = list(dict.fromkeys(t for t in re.findall(r"\w+", normalize(element)) if (len(t) > 1 or t.isdigit()) and t not in stop))
        found = [t for t in terms if t in observed]
        missing = [t for t in terms if t not in observed]
        state = "unknown" if not terms else "observed" if not missing else "partial" if found else "not_observed"
        coverage.append({"element": element, "signal": state, "observed_terms": found, "not_observed_terms": missing})
    return {"eligible": eligible, "format": formatting, "mode": mode, "signals": signals,
            "python_syntax": syntax, "literal_examples": constructs, "expected_coverage": coverage,
            "limitations": "Présence lexicale et syntaxe seulement : ni preuve de vérité ni exécution de code."}
