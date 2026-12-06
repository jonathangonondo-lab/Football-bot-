import os
import logging
import requests
from datetime import datetime
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes
)

# =========================
# CONFIGURATION
# =========================

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
SPORTMONKS_TOKEN = os.getenv("SPORTMONKS_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

SPORTMONKS_URL = "https://api.sportmonks.com/v3/football"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

logger = logging.getLogger(__name__)


# =========================
# SPORTMONKS
# =========================

def sportmonks_request(endpoint, params=None):

    if not SPORTMONKS_TOKEN:
        raise ValueError("Token Sportmonks manquant.")

    parameters = params or {}
    parameters["api_token"] = SPORTMONKS_TOKEN

    response = requests.get(
        f"{SPORTMONKS_URL}/{endpoint}",
        params=parameters,
        timeout=25
    )

    response.raise_for_status()
    return response.json()


def get_matches():

    today = datetime.now().strftime("%Y-%m-%d")

    data = sportmonks_request(
        f"fixtures/date/{today}",
        {
            "include": "participants;league;state",
            "per_page": 50
        }
    )

    return data.get("data", [])


def get_match_details(fixture_id):

    data = sportmonks_request(
        f"fixtures/{fixture_id}",
        {
            "include": (
                "participants;league;state;"
                "scores;statistics.type"
            )
        }
    )

    return data.get("data", {})


# =========================
# EXTRACTION DES DONNÉES
# =========================

def get_team_names(match):

    teams = []

    for team in match.get("participants", []):
        teams.append(team.get("name", "Équipe inconnue"))

    return teams


def format_match(match):

    teams = get_team_names(match)

    home = teams[0] if len(teams) > 0 else "Inconnu"
    away = teams[1] if len(teams) > 1 else "Inconnu"

    league = match.get("league", {})
    league_name = league.get("name", "Compétition inconnue")

    return (
        f"⚽ {home} - {away}\n"
        f"🏆 {league_name}\n"
        f"🆔 ID : {match.get('id')}"
    )


def extract_statistics(match):

    statistics = []

    for stat in match.get("statistics", []):

        stat_type = stat.get("type", {})
        name = stat_type.get("name", "Statistique")

        value = stat.get("data", {}).get("value")

        if value is None:
            value = stat.get("value")

        statistics.append({
            "nom": name,
            "valeur": value,
            "equipe_id": stat.get("participant_id")
        })

    return statistics


# =========================
# GROQ AI
# =========================

def groq_analysis(match):

    if not GROQ_API_KEY:
        return "Analyse IA indisponible : clé Groq manquante."

    teams = get_team_names(match)

    league = match.get("league", {})
    league_name = league.get("name", "Inconnue")

    statistics = extract_statistics(match)

    if not statistics:
        return (
            "Les statistiques détaillées ne sont pas "
            "disponibles pour cette rencontre."
        )

    information = {
        "equipes": teams,
        "competition": league_name,
        "date": match.get("starting_at"),
        "statistiques": statistics
    }

    payload = {
        "model": "llama-3.3-70b-versatile",
        "messages": [
            {
                "role": "system",
                "content": (
                    "Tu es un assistant spécialisé dans "
                    "l'explication des statistiques du football. "
                    "Analyse uniquement les données fournies. "
                    "Distingue les faits des informations manquantes. "
                    "Ne prédis pas les vainqueurs et ne fournis "
                    "aucune probabilité de résultat. "
                    "Présente les points forts et les limites "
                    "des données sans inventer de statistiques. "
                    "Réponds en français avec une présentation claire."
                )
            },
            {
                "role": "user",
                "content": (
                    "Explique ces données footballistiques :\n"
                    + str(information)
                )
            }
        ],
        "temperature": 0.3,
        "max_tokens": 700
    }

    response = requests.post(
        GROQ_URL,
        headers={
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json"
        },
        json=payload,
        timeout=45
    )

    response.raise_for_status()

    result = response.json()

    return result["choices"][0]["message"]["content"]


# =========================
# COMMANDES TELEGRAM
# =========================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    message = (
        "👋 BIENVENUE SUR FOOTBALL ANALYSIS AI\n\n"
        "Je suis ton assistant d'analyse footballistique.\n\n"
        "📌 Commandes disponibles :\n\n"
        "/matchs - Matchs du jour\n"
        "/resume ID - Résumé statistique\n"
        "/help - Aide\n\n"
        "Les analyses reposent sur les données disponibles."
    )

    await update.message.reply_text(message)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    await update.message.reply_text(
        "📚 GUIDE D'UTILISATION\n\n"
        "/start : Accueil\n"
        "/matchs : Rencontres du jour\n"
        "/resume ID : Analyse statistique d'une rencontre\n"
    )


async def matchs(update: Update, context: ContextTypes.DEFAULT_TYPE):

    await update.message.reply_text(
        "⏳ Récupération des rencontres..."
    )

    try:

        matches = get_matches()

        if not matches:
            await update.message.reply_text(
                "Aucun match disponible pour aujourd'hui."
            )
            return

        message = "⚽ RENCONTRES DU JOUR\n\n"

        for match in matches[:20]:
            message += format_match(match) + "\n\n"

        await update.message.reply_text(
            message,
            disable_web_page_preview=True
        )

    except Exception as error:

        logger.exception("Erreur matchs")

        await update.message.reply_text(
            f"Erreur lors de la récupération : {error}"
        )


async def resume(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if not context.args:
        await update.message.reply_text(
            "Utilisation : /resume ID"
        )
        return

    fixture_id = context.args[0]

    if not fixture_id.isdigit():
        await update.message.reply_text(
            "L'identifiant doit être numérique."
        )
        return

    await update.message.reply_text(
        "🤖 Récupération et explication des statistiques..."
    )

    try:

        match = get_match_details(fixture_id)

        if not match:
            await update.message.reply_text(
                "Rencontre introuvable."
            )
            return

        analysis = groq_analysis(match)

        teams = get_team_names(match)

        title = "⚽ ANALYSE STATISTIQUE\n"
        title += " vs ".join(teams) + "\n\n"

        await update.message.reply_text(
            title + analysis
        )

    except Exception:

        logger.exception("Erreur analyse")

        await update.message.reply_text(
            "Impossible de réaliser cette analyse. "
            "Vérifie l'identifiant et les accès API."
        )


# =========================
# LANCEMENT DU BOT
# =========================

def main():

    required = [
        TELEGRAM_TOKEN,
        SPORTMONKS_TOKEN,
        GROQ_API_KEY
    ]

    if not all(required):
        raise RuntimeError(
            "Une ou plusieurs variables API sont manquantes."
        )

    application = (
        ApplicationBuilder()
        .token(TELEGRAM_TOKEN)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CommandHandler("matchs", matchs)
    )

    application.add_handler(
        CommandHandler("resume", resume)
    )

    logger.info("Football Analysis AI démarré.")

    application.run_polling()


if __name__ == "__main__":
    main()
