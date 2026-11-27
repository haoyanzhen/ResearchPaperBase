"""Keep comparative and absolute model-completeness claims distinct in cited conclusions."""

import re

# Keep each model description within its clause. A mention of a complete catalogue,
# or a complete model of a different physical system, is not support for this conclusion.
MODEL = r"(?:[\w-]+\s+){0,2}model\b|(?:的)?(?:噪声|探测器|统计)?模型"
LEVEL = re.compile(
    rf"(?P<comparison>\b(?:more|less)\s+complete\s+(?:{MODEL})|(?:更为|更加|相对|较为|较|更)完整(?:的)?(?:噪声|探测器|统计)?模型)"
    rf"|(?P<absolute>\b(?:complete|exhaustive)\s+(?:{MODEL})|完整(?:的)?(?:噪声|探测器|统计)?模型)",
    re.I,
)
PREDICATE = re.compile(
    r"\b(?:model|mixture)\s+(?:is|was|seems)\s+(?:(?P<comparison>more|less)\s+)?complete\b"
    r"|(?:模型|混合物)(?:是|已|属于)?(?P<zh_comparison>更加|更为|相对|较为|更|较)?完整(?:的)?",
    re.I,
)
EXHAUSTIVE = re.compile(
    r"\b(?:accounts? for|captures?|includes?|covers?|describes?|explains?)\s+"
    r"(?:all|every)\s+(?:the\s+)?(?:detector[\s-]+)?noise(?:[\s-]+(?:sources?|components?|terms?))?\b"
    r"|(?:涵盖|囊括|解释|包含|覆盖|描述|穷尽)(?:了)?(?:所有|全部|一切)(?:探测器)?噪声(?:来源|源|分量|项)?",
    re.I,
)
CLAUSES = re.compile(
    r"[.!?。！？；;\n]+|\b(?:whereas|although|but)\b|(?:然而|但是|但(?!(?:并非)))", re.I
)
DENIAL = re.compile(
    r"\b(?:not|never|isn['’]t|cannot|can['’]t|cannot conclude|does not establish|"
    r"no evidence|insufficient evidence|unknown whether|unclear whether|whether)\b"
    r"|而非|不(?:是|能|足以|代表|意味着|等于|认为|说明|可)|未(?:知|必|能|证明|确定)|并非|是否|无法|不能确定",
    re.I,
)
NEGATED_IDENTITY = re.compile(
    r"^\s*(?:(?:is|was|would be|can be|corresponds to)\s+(?:not|never)\b|isn['’]t\b|"
    r"(?:并非|并不是|不是|并不对应|不等于))",
    re.I,
)
TECHNICAL = re.compile(r"[a-z][a-z0-9-]*", re.I)
STOP = set(
    "a an the is was were are thus that of to with as and or for in under by from this its "
    "complete exhaustive more less model models corresponds correspond corresponding "
    "constitutes meaning "
    "noise detector detectors real introduce additional mixture mixed mixing would be pure only "
    "rather than not leading likely observed can includes based on assuming conditions "
    "full study improved provides provide represents represent constitutes offers all every "
    "actually therefore hence consequently fully completely".split()
)
ALIASES = (
    ("泊松", "poisson"),
    ("高斯", "gaussian"),
    ("理想条件", "ideal conditions"),
    ("校准", "calibration"),
    ("标定", "calibration"),
)
SCOPE = re.compile(
    r"\b(?:under|assuming|provided that|only when|only if|within)\s+([^,，]+)"
    r"|(?:仅)?在([^,，]+?)(?:下|时|内)",
    re.I,
)
ISSUE = (
    "The cited source calls this a more complete model. Preserve that comparative claim, "
    "or cite a passage explicitly establishing absolute completeness for the same model."
)


def _terms(clause):
    normalized = clause.lower()
    for local, term in ALIASES:
        normalized = normalized.replace(local, " " + term + " ")
    return set(TECHNICAL.findall(normalized.replace("-", " "))) - STOP


def _scope_key(text):
    # Keep condition order, negation, and unrecognized Chinese words. Untranslated
    # conditions may conservatively differ; silently dropping a modifier is unsafe.
    normalized = text.lower().replace("非", " non ").replace("不理想", "non ideal")
    for local, term in ALIASES:
        normalized = normalized.replace(local, " " + term + " ")
    return " ".join(normalized.replace("-", " ").split())


def _descriptions(text):
    # Rejoin PDF layout lines before clause splitting; original evidence is never changed.
    text = " ".join(text.split())
    for clause in CLAUSES.split(text):
        for pattern in (LEVEL, PREDICATE, EXHAUSTIVE):
            for match in pattern.finditer(clause):
                scopes = set()
                scope_terms = set()
                for scope in SCOPE.finditer(clause):
                    qualification = next(x for x in scope.groups() if x)
                    scopes.add(_scope_key(qualification))
                    scope_terms.update(_terms(qualification))

                preceding = re.split(r"[,，]", clause[: match.start()])[-1]
                if (
                    DENIAL.search(preceding)
                    or DENIAL.search(match[0])
                    or NEGATED_IDENTITY.match(clause[match.end() :])
                ):
                    continue
                comparative = any(
                    value for key, value in match.groupdict().items() if "comparison" in key
                )
                # Model identity is normally the complement ("... is a Poisson–Gaussian
                # mixture") or the subject ("the mixture is the complete model"). Prefer
                # the local clause to avoid matching an unrelated model in an earlier clause.
                left = re.split(r"[,，]", clause[: match.start()])[-1]
                right = re.split(r"[,，]", clause[match.end() :])[0]
                descriptor = "" if pattern is EXHAUSTIVE else match[0]
                terms = _terms(left + " " + right + " " + descriptor) - scope_terms
                yield comparative, terms, scopes


# A domain of validity need not be the sole domain. Bind the comparison to the
# same approximation and observation regime in the attached quotations.
DOMAIN = re.compile(
    r"\bphoton[\s-]+limited\s+(?:regimes?|conditions?)\b|光子(?:受限|限制)(?:条件|情形|区域|环境)?",
    re.I,
)
APPROX = re.compile(
    r"\b(?:valid\s+approximation|approximation\s+is\s+valid)\b|有效近似|近似(?:是|才)?有效", re.I
)
DOMAIN_PREFIX = re.compile(
    r"(?P<only>\b(?:only|exclusively)\s+(?:in|under)\s+(?:the\s+)?|(?:仅仅|仅|只)(?:限于|在))$",
    re.I,
)
DOMAIN_SUFFIX = re.compile(r"^(?:\s+only\b(?!\s+(?:if|when|because)\b)|(?:下|时|中)?才)", re.I)
DISTRIBUTION = re.compile(r"poisson|gaussian|泊松|高斯", re.I)
DOMAIN_ISSUE = (
    "The source establishes a valid approximation in photon-limited regimes. It does not "
    "establish that this is its only valid regime. Remove the exclusivity or cite direct support."
)


def _domains(text):
    for clause in CLAUSES.split(" ".join(text.split())):
        domain = DOMAIN.search(clause)
        approximation = APPROX.search(clause)
        if not (domain and approximation):
            continue
        # "Only X is valid in D" limits the subject; "X is valid only in D"
        # and "X is valid in D only" limit the observation regime.
        prefix = clause[: domain.start()]
        leading = DOMAIN_PREFIX.search(prefix)
        trailing = DOMAIN_SUFFIX.match(clause[domain.end() :])
        marker_start = leading.start() if leading else domain.end()
        exclusive = bool(
            (leading or trailing)
            and not DENIAL.search(re.split(r"[,，—]", clause[:marker_start])[-1])
        )
        right = max(domain.end(), approximation.end())
        subject = frozenset(_scope_key(m[0]) for m in DISTRIBUTION.finditer(clause[:right]))
        yield subject, exclusive


def completeness_issues(cited_claims):
    for refs, claim in cited_claims:
        sources = [entry for _, quote in refs for entry in _descriptions(quote)]
        for subject, exclusive in _domains(claim):
            if exclusive:
                cited = [
                    level
                    for _, quote in refs
                    for other, level in _domains(quote)
                    if subject == other or not subject or not other
                ]
                if cited and not any(cited):
                    return [DOMAIN_ISSUE]
        for comparative, identity, limits in _descriptions(claim):
            if comparative or not identity:
                continue
            # Require evidence for the same model. Shared generic words such as
            # "model", "detector", or "noise" do not identify one.
            related = [(level, scopes) for level, terms, scopes in sources if terms == identity]
            if related and not any(
                not level and (not scopes or scopes == limits) for level, scopes in related
            ):
                return [ISSUE]
    return []
