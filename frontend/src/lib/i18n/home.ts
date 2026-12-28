import { messages } from "./messages";

// Home page and first-run setup.
export const home = messages({
  tr: {
    "home.heroTitle": "Popülerlik değil, kanıt.",
    "home.heroSub":
      "Advanced Web Search; güncel, doğrulanmış ve yüksek kaliteli kaynakları çoklu-ajan mimarisiyle tarar. Arama motorlarının popülerlik sıralamasını aşar.",
    "home.queryLabel": "Araştırma sorunuz",
    "home.queryPlaceholder":
      "Örn. GLP-1 ilaçlarının uzun vadeli kardiyovasküler etkileri nelerdir?",
    "home.reportLanguage": "Rapor dili",
    "home.reportLanguageHint":
      "Bir veya birden fazla dil seçin. Her dil ayrı ve paralel üretilir.",
    "home.requireApproval": "Plan onayı iste",
    "home.requireApprovalHint":
      "Araştırma başlamadan önce alt-soruları düzenleyip onaylayın.",
    "home.depth": "Arama derinliği",
    "home.submit": "Araştır",
    "home.submitting": "Başlatılıyor…",
    "home.recent": "Son projeler",
    "home.noProjects": "Henüz proje yok. İlk araştırmanızı başlatın.",
    "home.value1": "Doğrulanmış iddialar",
    "home.value1d":
      "Her iddia, çapraz kaynaklarla adversaryal biçimde doğrulanır.",
    "home.value2": "Güncel kaynaklar",
    "home.value2d":
      "Akademik, ön-baskı ve web kaynaklarını tazelik için sıralar.",
    "home.value3": "Yüksek kalite",
    "home.value3d": "Otorite, kanıt türü ve atıf etkisine göre puanlanır.",
    "home.startFailed": "Araştırma başlatılamadı",
    "home.quotaHint":
      "Bu derinlik çok sayıda model çağrısı yapar ve {name} limitinizden hissedilir ölçüde harcar.",
    "home.quotaLeft": "Kalan ({limit}): {percent}.",
    "home.quotaReached":
      "{name} kullanım limitiniz dolu. Araştırma, limit yenilenene kadar duraklar.",

    "depth.quick": "Hızlı",
    "depth.standard": "Standart",
    "depth.deep": "Derin",
    "depth.exhaustive": "Kapsamlı",
    "depth.quick.desc": "4 alt-konu, tek tur, hızlı tarama",
    "depth.standard.desc": "8 alt-konu, çok-turlu, dengeli",
    "depth.deep.desc": "12 alt-konu, çok-turlu, atıf snowballing, çift-dilli",
    "depth.exhaustive.desc":
      "16+ alt-konu, derin özyineleme, agresif snowballing, çift-dilli",

    "setup.title": "Araştırmaları yürütecek modeli seçin",
    "setup.looking": "Bu bilgisayardaki programlara bakılıyor…",
    "setup.useIt": "Bunu kullan",
    "setup.planNote":
      "Kendi hesabınızla çalışır ve planınızın kullanım limitinden harcar. API anahtarı gerekmez.",
    "setup.otherWays": "Diğer yollar:",
    "setup.apiKey": "API anahtarı",
    "setup.choice.cli": "Claude Code, Codex veya OpenCode",
    "setup.choice.cliHint": "Programı kurun, mevcut planınızı kullanın.",
    "setup.choice.ollama": "Ollama",
    "setup.choice.ollamaHint": "Model kendi bilgisayarınızda çalışır.",
    "setup.choice.keyHint": "Kullandıkça ödersiniz.",
    "setup.reason.none": "Henüz bir model seçilmedi.",
    "setup.reason.vault_locked":
      "Kayıtlı API anahtarlarınız var, ama anahtar kasası kilitli.",
    "setup.reason.no_key": "Seçili bulut sağlayıcısı için API anahtarı yok.",
    "setup.reason.endpoint_not_configured":
      "Kendi sunucunuz seçili, ama adresi veya model adı eksik.",
    "setup.reason.ollama_unavailable":
      "Ollama seçili, ama şu anda ulaşılamıyor ya da yüklü modeli yok.",
    "setup.reason.cli": "Seçili sağlayıcı şu anda çalışmıyor. {name}: {state}.",
  },
  en: {
    "home.heroTitle": "Evidence, not popularity.",
    "home.heroSub":
      "Advanced Web Search scans current, verified, high-quality sources with a multi-agent architecture. It goes beyond the popularity ranking of search engines.",
    "home.queryLabel": "Your research question",
    "home.queryPlaceholder":
      "e.g. What are the long-term cardiovascular effects of GLP-1 drugs?",
    "home.reportLanguage": "Report language",
    "home.reportLanguageHint":
      "Pick one or more languages. Each is generated separately, in parallel.",
    "home.requireApproval": "Require plan approval",
    "home.requireApprovalHint":
      "Edit and approve the sub-questions before research starts.",
    "home.depth": "Search depth",
    "home.submit": "Research",
    "home.submitting": "Starting…",
    "home.recent": "Recent projects",
    "home.noProjects": "No projects yet. Start your first research.",
    "home.value1": "Verified claims",
    "home.value1d": "Every claim is adversarially verified across sources.",
    "home.value2": "Current sources",
    "home.value2d": "Ranks academic, preprint and web sources for freshness.",
    "home.value3": "High quality",
    "home.value3d": "Scored by authority, evidence type and citation impact.",
    "home.startFailed": "Research could not be started",
    "home.quotaHint":
      "This depth makes many model calls and uses a noticeable share of your {name} limits.",
    "home.quotaLeft": "Left ({limit}): {percent}.",
    "home.quotaReached":
      "Your {name} usage limit is reached. Research will pause until it resets.",

    "depth.quick": "Quick",
    "depth.standard": "Standard",
    "depth.deep": "Deep",
    "depth.exhaustive": "Exhaustive",
    "depth.quick.desc": "4 subtopics, single round, fast scan",
    "depth.standard.desc": "8 subtopics, multi-round, balanced",
    "depth.deep.desc":
      "12 subtopics, multi-round, citation snowballing, bilingual",
    "depth.exhaustive.desc":
      "16+ subtopics, deep recursion, aggressive snowballing, bilingual",

    "setup.title": "Choose a model to run your research",
    "setup.looking": "Looking for programs on this computer…",
    "setup.useIt": "Use it",
    "setup.planNote":
      "Runs with your own account and uses your plan's limits. No API key needed.",
    "setup.otherWays": "Other ways:",
    "setup.apiKey": "API key",
    "setup.choice.cli": "Claude Code, Codex or OpenCode",
    "setup.choice.cliHint": "Install one and use the plan you already have.",
    "setup.choice.ollama": "Ollama",
    "setup.choice.ollamaHint": "The model runs on your own computer.",
    "setup.choice.keyHint": "Pay for what you use.",
    "setup.reason.none": "No model has been chosen yet.",
    "setup.reason.vault_locked":
      "You have stored API keys, but the key vault is locked.",
    "setup.reason.no_key": "The chosen cloud provider has no API key.",
    "setup.reason.endpoint_not_configured":
      "Your own server is chosen, but its address or model name is missing.",
    "setup.reason.ollama_unavailable":
      "Ollama is chosen, but it cannot be reached or has no models.",
    "setup.reason.cli":
      "The chosen provider is not working right now. {name}: {state}.",
  },
});
