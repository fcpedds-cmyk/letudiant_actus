from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
import re
from xml.etree.ElementTree import Element, SubElement, ElementTree
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

URL = "https://www.letudiant.fr/fil-actu.html"
OUTPUT_XML = Path("flux-letudiant.xml")


def nettoyer_titre(texte: str) -> str:
    # Retire "Ajouter aux favoris" en fin de chaîne (insensible à la casse)
    texte = re.sub(r"\s*ajouter aux favoris\s*$", "", texte, flags=re.IGNORECASE)
    # Retire un éventuel temps de lecture collé juste avant (ex. "2 min", "3 min")
    texte = re.sub(r"\s*\d+\s*min\s*$", "", texte, flags=re.IGNORECASE)
    return " ".join(texte.split()).strip()


def recuperer_html(url: str) -> str:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="fr-FR")
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(3000)
        html = page.content()
        browser.close()
    return html


def trouver_image(bloc, lien) -> str | None:
    conteneur = lien.find_parent(["article", "li", "div"]) or bloc
    for img in conteneur.find_all("img"):
        src = (
            img.get("data-src")
            or img.get("data-lazy-src")
            or img.get("src")
            or ""
        ).strip()
        if not src or src.startswith("data:image") or "svg" in src.lower():
            continue
        if src.startswith("//"):
            src = "https:" + src
        elif src.startswith("/"):
            src = "https://www.letudiant.fr" + src
        return src
    return None


def extraire_articles(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    articles = []

    zone_principale = soup.find("main") or soup
    mots_exclus = (
        "/recherche",
        "/orientation.html",
        "/college.html",
        "/lycee.html",
        "/test.html",
        "/annuaire-",
        "/simulateur-",
        "/classement-",
        "fil-actu.html",
    )

    for bloc in zone_principale.select("article, li, div"):
        lien = bloc.find("a", href=True)
        if not lien:
            continue

        href = lien.get("href", "").strip()
        titre_brut = " ".join(lien.get_text(" ", strip=True).split())
        titre = nettoyer_titre(titre_brut)

        if not href or not titre or len(titre) < 25:
            continue

        if href.startswith("/"):
            href = "https://www.letudiant.fr" + href

        if "letudiant.fr" not in href:
            continue

        if any(motif in href for motif in mots_exclus):
            continue

        if titre.lower().endswith("voir tout"):
            continue

        if any(a["link"] == href for a in articles):
            continue

        image_url = trouver_image(bloc, lien)

        articles.append({
            "title": titre,
            "link": href,
            "description": titre,
            "image": image_url,
        })

        if len(articles) >= 20:
            break

    return articles


def generer_rss(articles: list[dict], chemin_sortie: Path) -> None:
    rss = Element("rss", version="2.0")
    channel = SubElement(rss, "channel")

    SubElement(channel, "title").text = "L'Étudiant - Fil actu"
    SubElement(channel, "link").text = URL
    SubElement(channel, "description").text = "Flux généré localement depuis L'Étudiant"
    SubElement(channel, "lastBuildDate").text = format_datetime(datetime.now(timezone.utc))

    for art in articles:
        item = SubElement(channel, "item")
        SubElement(item, "title").text = art["title"]
        SubElement(item, "link").text = art["link"]
        SubElement(item, "guid").text = art["link"]
        SubElement(item, "description").text = art["description"]
        if art.get("image"):
            SubElement(
                item,
                "enclosure",
                url=art["image"],
                type="image/jpeg",
            )

    tree = ElementTree(rss)
    tree.write(chemin_sortie, encoding="utf-8", xml_declaration=True)


def main() -> None:
    html = recuperer_html(URL)
    articles = extraire_articles(html)
    print(f"{len(articles)} éléments trouvés.")
    generer_rss(articles, OUTPUT_XML)
    print(f"Fichier généré : {OUTPUT_XML.resolve()}")


if __name__ == "__main__":
    main()
