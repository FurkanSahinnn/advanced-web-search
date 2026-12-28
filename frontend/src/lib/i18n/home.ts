import { messages } from "./messages";

// Home page and first-run setup.
export const home = messages({
  tr: {
    "home.heroTitle": "Popülerlik değil, kanıt.",
    "home.heroSub":
      "Bir soru sorun; akademik dizinlerde ve web'de aransın, kaynaklar puanlansın, sonuç her atıfı kaynağıyla karşılaştırılmış bir rapor olsun.",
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
    "home.recent": "Projeler",
    "home.noProjects": "Henüz proje yok. İlk araştırmanızı başlatın.",
    "home.startFailed": "Araştırma başlatılamadı",
    "home.quotaHint":
      "Bu derinlik çok sayıda model çağrısı yapar ve {name} limitinizden hissedilir ölçüde harcar.",
    "home.quotaLeft": "Kalan ({limit}): {percent}.",
    "home.quotaReached":
      "{name} kullanım limitiniz dolu. Araştırma, limit yenilenene kadar duraklar.",
    "home.moreOptions": "Diğer seçenekler",
    "home.approvalOn": "plan onayı açık",
    "home.opinionOn": "ikinci görüş",
    "home.examples": "Örnek sorular",
    "home.example.1":
      "Haftada dört gün çalışma verimliliği ve çalışan sağlığını nasıl etkiliyor?",
    "home.example.2":
      "Aralıklı oruç, kalori kısıtlamasından daha mı etkili? Kanıtlar ne diyor?",
    "home.example.3":
      "Katı hal bataryaların seri üretiminin önündeki teknik engeller neler?",
    "home.example.4":
      "Yapay zekâ kodlama asistanları yazılımcıların üretkenliğini artırıyor mu?",
    "home.filter": "Duruma göre süz",
    "home.filter.all": "Tüm durumlar",
    "home.filter.active": "Sürenler",
    "home.filter.done": "Tamamlananlar",
    "home.filter.stopped": "Yarım kalanlar",
    "home.searchProjects": "Projelerde ara",
    "home.noMatch": "Bu filtrelere uyan proje yok.",
    "home.loadFailed": "Projeler yüklenemedi",
    "home.deleted": "Proje silindi",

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
      "Ask a question. It is searched in academic indexes and on the web, the sources are scored, and you get a report in which every citation was compared with its source.",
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
    "home.recent": "Projects",
    "home.noProjects": "No projects yet. Start your first research.",
    "home.startFailed": "Research could not be started",
    "home.quotaHint":
      "This depth makes many model calls and uses a noticeable share of your {name} limits.",
    "home.quotaLeft": "Left ({limit}): {percent}.",
    "home.quotaReached":
      "Your {name} usage limit is reached. Research will pause until it resets.",
    "home.moreOptions": "More options",
    "home.approvalOn": "plan approval on",
    "home.opinionOn": "second opinion",
    "home.examples": "Example questions",
    "home.example.1":
      "How does a four-day work week affect productivity and employee health?",
    "home.example.2":
      "Is intermittent fasting more effective than calorie restriction? What is the evidence?",
    "home.example.3":
      "What technical obstacles stand in the way of mass-producing solid-state batteries?",
    "home.example.4":
      "Do AI coding assistants make software developers more productive?",
    "home.filter": "Filter by status",
    "home.filter.all": "Any status",
    "home.filter.active": "In progress",
    "home.filter.done": "Done",
    "home.filter.stopped": "Unfinished",
    "home.searchProjects": "Search projects",
    "home.noMatch": "No project matches these filters.",
    "home.loadFailed": "Projects could not be loaded",
    "home.deleted": "Project deleted",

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
