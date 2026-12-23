"""Common French, Spanish and German request words, in English.

The router and the first look at a task know English words only. With
`other_languages = true` they look at the prompt with known words in English. This is a word list, not a translation: it covers how people name
software work, and nothing else. The prompt that is sent to a model never changes.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

#: Words that show which language a prompt is written in.
_MARKERS = {
    "fr": "le la les un une des du est et pour dans avec sur ce cette mon ma mes notre nos que qui "
    "pas il je tu nous vous au aux en de sont faut comment pourquoi quel quelle ne se sans plus",
    "es": "el la los las un una unos del es y para en con sobre este esta mi mis nuestro nuestra que "
    "no se yo al de son hay como por porque cual cuando sin mas lo su",
    "de": "der die das ein eine einen einem einer ist und fur im in mit auf diese dieser dieses mein "
    "meine unser unsere dass nicht ich du wir zu den dem des sind wie warum welche ohne mehr es",
    "en": "the a an is and for in with on this that my our not it i you we to of are how why which "
    "what should do does before after when from be",
}

#: Further words that say nothing about the task. Not used to tell the language.
_FILLER = {
    "fr": "a ai aie apres as assez aucun aucune aussi autre autres avait avant avec avoir beaucoup "
    "bien car ces cet chaque chez comme deja depuis dois doit doivent donc elle elles encore entre "
    "etait etre eux fais faire fait fois ici ils jamais juste la leur leurs lui meme mes moi moins "
    "n ni non on ont ou oui par parce peut peux plutot pouvoir puis puisse quand quoi sa sera ses "
    "si soit son sous suis tes toi ton tres trop va veut veux vers voici voila vont vos votre d l "
    "c j m qu s t y",
    "es": "a ahora algun alguna ante antes asi aun aunque cada casi cosas cuando dar debe deben "
    "debo desde despues donde dos e ella ellos entonces entre era eres esa ese esos esta estan "
    "estar estas estos estoy fue gran ha hace hacer hacia han hasta haz he incluso ir ja la las le "
    "les lo luego me mejor menos mia mio mismo mucho muy nada ni nos nosotros nunca o os otra otro "
    "pero poco poder pues pueda puede pueden puedo quiero sea segun ser si sido siempre sobre solo "
    "somos son soy su sus tal tambien tan tanto te tener tengo ti tiene toda todo tu tus u usted va "
    "vamos ver voy ya",
    "de": "ab aber als also am an ander andere anderen auch aus bei beim bevor bin bis bist bitte "
    "da dabei damit danach dann daran darf darum davon dazu denn deren doch dort durch eines er "
    "erst etwa euch euer fuhre gegen gibt gib haben hat hatte heraus hier hin hinter ihm ihn ihr "
    "ihre immer ins ja jede jeden jeder jetzt kann kannst kein keine keinen konnen konnte lassen "
    "mach machen mal man mehr mich mir muss mussen nach neben nein nimm noch nun nur ob oder ohne "
    "schon sehr sein seine selbst sich sie sind so soll sollen sollte sonst uber um uns unter viel "
    "vom von vor wann war waren was weil weiter wenn wer werden wieder will wird wo wollen wurde "
    "zum zur zuerst zusammen zwischen",
}

_QUESTIONS = frozenset(
    [
        "comment",
        "pourquoi",
        "quand",
        "quel",
        "quelle",
        "quels",
        "quelles",
        "qui",
        "como",
        "cuando",
        "cual",
        "quien",
        "donde",
        "wie",
        "warum",
        "wann",
        "welche",
        "welcher",
        "welches",
        "wer",
        "wo",
    ]
)
_VAGUE = frozenset("ca cela truc machin eso esto algo cosa etwas sowas".split())  # noqa: SIM905

# Beginnings of words, without accents, longest first. The same list serves
# every ending: "deploy" covers "deployer", "deploie" needs its own entry.
_WORDS = {
    "fr": """
    corrig=fix repar=fix ajout=add implement=implement constru=build cre=create ecri=write
    redig=write modifi=change chang=change amelior=improve optimis=optimize refactor=refactor
    refactoris=refactor supprim=delete effac=delete renomm=rename deplac=move migr=migrate
    deploi=deploy deploy=deploy publi=release livr=release annul=rollback redemarr=restart
    revoi=review revue=review relis=review verifi=verify audit=audit compar=compare resum=summarize
    recherch=research evalu=evaluate expliqu=explain mesur=measure planifi=plan plan=plan
    decoup=decompose
    etape=steps
    base=database donnees=data schema=schema tabl=table requet=query mot=word passe=password
    paiement=payment factur=billing connexion=login authentif=auth utilisateur=user serveur=server
    fichier=file fonction=function bogue=bug bug=bug erreur=error echou=fail panne=failing
    test=test essai=test navigateur=browser interface=ui couleur=colors polic=typography
    lent=slow rapid=fast cache=cache cout=cost jeton=tokens contexte=context memoire=memory
    souven=remember tache=task session=session sauvegard=backup securit=security
    planificat=schedule cron=cron nuit=nightly production=production tous=all toutes=all
    plusieurs=several api=api point=endpoint sortie=output format=format json=json
    competence=skill livre=book agent=agent equipe=team automatis=automate remplac=fallback
    secours=fallback modele=model budget=budget depens=spend prouv=evidence preuv=evidence
    priorit=priority boucl=loop juge=judge
    """,
    "es": """
    corrig=fix correg=fix arregl=fix repar=fix anad=add agreg=add implement=implement
    constru=build cre=create escrib=write redact=write modific=change cambi=change mejor=improve
    optimiz=optimize refactoriz=refactor elimin=delete borr=delete renombr=rename mov=move
    migr=migrate despleg=deploy desplieg=deploy public=release revert=rollback reinici=restart
    revis=review verific=verify comprueb=verify audit=audit compar=compare resum=summarize
    investig=research evalu=evaluate expli=explain mid=measure medi=measure planific=plan plan=plan
    paso=steps
    base=database datos=data esquema=schema tabl=table consult=query contrasen=password
    pago=payment factur=billing sesion=session autentic=auth usuari=user servidor=server
    archivo=file fichero=file funcion=function error=error fall=fail prueb=test navegador=browser
    interfaz=ui color=colors tipograf=typography lent=slow rapid=fast cache=cache cost=cost
    token=tokens context=context memoria=memory record=remember tarea=task copia=backup
    segurid=security cron=cron noche=nightly noct=nightly produccion=production todos=all todas=all
    varios=several api=api salida=output format=format json=json habilidad=skill libro=book
    agente=agent equipo=team automatiz=automate reserva=fallback modelo=model presupuest=budget
    gast=spend evidencia=evidence priorid=priority bucle=loop juez=judge
    """,
    "de": """
    behe=fix reparier=fix korrigier=fix fuge=add hinzu=add implementier=implement bau=build
    erstell=create schreib=write ander=change verbesser=improve optimier=optimize
    refaktorier=refactor losch=delete entfern=delete umbenenn=rename verschieb=move
    migrier=migrate migration=migrate veroffentlich=release bereitstell=deploy deploy=deploy
    zuruckroll=rollback neustart=restart uberpruf=review pruf=review vergleich=compare
    zusammenfass=summarize fass=summarize recherchier=research untersuch=investigate bewert=evaluate
    erklar=explain mess=measure miss=measure plan=plan schritt=steps
    datenbank=database daten=data schema=schema tabell=table abfrag=query passwort=password
    zahlung=payment rechnung=billing anmeld=login authentif=auth benutzer=user nutzer=user
    server=server datei=file funktion=function fehler=error fehlschl=fail test=test browser=browser
    oberflache=ui farb=colors schrift=typography langsam=slow schnell=fast cache=cache kosten=cost
    token=tokens kontext=context speicher=memory merk=remember aufgabe=task sitzung=session
    sicherung=backup sicherheit=security cron=cron nacht=nightly produktion=production alle=all
    mehrere=several api=api schnittstelle=api ausgabe=output format=format json=json
    fahigkeit=skill buch=book agent=agent team=team automatisier=automate ersatz=fallback
    modell=model budget=budget ausgeb=spend beweis=evidence beleg=evidence priorit=priority
    schleife=loop richter=judge
    """,
}


def _plain(text: str) -> list[str]:
    """Lowercase words without accents."""
    folded = unicodedata.normalize("NFKD", text.lower().replace("\u00df", "ss"))
    return re.findall(r"[a-z0-9]+", "".join(c for c in folded if not unicodedata.combining(c)))


@lru_cache(maxsize=1)
def _glossary() -> dict[str, list[tuple[str, str]]]:
    return {
        language: sorted(
            (tuple(pair.split("=")) for pair in text.split()),  # type: ignore[misc]
            key=lambda pair: -len(pair[0]),
        )
        for language, text in _WORDS.items()
    }


@lru_cache(maxsize=1)
def _marker_sets() -> dict[str, frozenset[str]]:
    return {language: frozenset(text.split()) for language, text in _MARKERS.items()}


def detect(prompt: str) -> str:
    """fr, es or de when the prompt clearly is, otherwise en."""
    words = _plain(prompt)
    counts = {
        language: sum(word in marks for word in words) for language, marks in _marker_sets().items()
    }
    best = max(("fr", "es", "de"), key=lambda language: counts[language])
    return best if counts[best] >= 2 and counts[best] > counts["en"] else "en"


def _translated(prompt: str, language: str) -> list[tuple[str, str | None]]:
    """(word, English word or None) for every word that carries meaning."""
    words = _plain(prompt)
    marks = _marker_sets()[language] | frozenset(_FILLER[language].split())
    found: list[tuple[str, str | None]] = [("", "how")] if words[0] in _QUESTIONS else []
    for word in words:
        if word in _VAGUE:
            found.append((word, "it"))
        elif word not in marks:
            english = next(
                (e for start, e in _glossary()[language] if word.startswith(start)), None
            )
            found.append((word, english))
    return found


def as_english(prompt: str) -> str:
    """Only the words that carry meaning, in English where the word is known."""
    language = detect(prompt)
    if language == "en":
        return prompt
    return " ".join(english or word for word, english in _translated(prompt, language))
