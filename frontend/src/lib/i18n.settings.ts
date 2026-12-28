// Strings of the settings, model providers, first-run setup and run recovery.
// Merged into the main dictionaries in i18n.ts.

type Dict = Record<string, string>;

export const tr: Dict = {
  "nav.main": "Ana menü",
  "nav.language": "Arayüz dili",

  "common.copy": "Kopyala",
  "common.copyFailed": "Kopyalanamadı",
  "common.copyCommand": "Komutu kopyala: {command}",
  "common.networkError":
    "Sunucuya ulaşılamıyor. Uygulamanın hâlâ çalıştığından emin olun.",

  "status.created": "Oluşturuldu",
  "status.planning": "Planlanıyor",
  "status.connecting": "Bağlanıyor",
  "status.paused": "Duraklatıldı",
  "status.done": "Tamamlandı",

  "time.d": "g",
  "time.h": "sa",
  "time.m": "dk",
  "time.seconds": "{n} sn",
  "time.ago": "{duration} önce",
  "time.justNow": "az önce",

  // ----- Errors reported by model providers -----
  "llmError.auth": "Oturum açma veya anahtar sorunu",
  "llmError.rate_limit": "Kullanım limitine ulaşıldı",
  "llmError.timeout": "Yanıt zamanında gelmedi",
  "llmError.not_installed": "Kurulu değil",
  "llmError.unavailable": "Şu anda ulaşılamıyor",
  "llmError.bad_request": "İstek kabul edilmedi",
  "llmError.server": "Sağlayıcı tarafında hata",
  "llmError.unknown": "Yanıt alınamadı",

  // ----- Settings frame -----
  "settings.section.providers": "Sağlayıcılar",
  "settings.section.roles": "Roller",
  "settings.section.research": "Araştırma",
  "settings.section.sources": "Kaynaklar",
  "settings.section.usage": "Kullanım",
  "settings.loadFailed": "Ayarlar yüklenemedi",
  "settings.saveFailed": "Kaydedilemedi",
  "settings.unsaved": "Kaydedilmemiş değişiklik var",
  "settings.discard": "Vazgeç",
  "settings.saveChoice": "Seçimi kaydet",
  "settings.resetDefaults": "Varsayılanlara dön",

  // ----- Providers -----
  "providers.intro":
    "Araştırmaları hangi yapay zekânın yürüteceğini seçin. Bu bilgisayardaki Claude Code, Codex veya OpenCode için API anahtarı gerekmez.",
  "providers.current": "Araştırmalarda kullanılan",
  "providers.auto": "Otomatik",
  "providers.autoShort": "bulut, sunucu, Ollama",
  "providers.autoHint":
    "Otomatik seçim sırayla API anahtarı olan bulut sağlayıcısını, kendi sunucunuzu ve Ollama'yı dener. Aboneliğinizi size sormadan harcamamak için Claude Code, Codex ve OpenCode'u kullanmaz.",
  "providers.group.computer": "Bu bilgisayarda",
  "providers.group.local": "Yerel sunucular",
  "providers.group.cloud": "Bulut (API anahtarı)",
  "providers.back": "Tüm sağlayıcılar",
  "providers.inUse": "Kullanımda",
  "providers.inUseLong": "Araştırmalarda kullanılıyor",
  "providers.use": "Araştırmalarda kullan",
  "providers.connection": "Bağlantı",
  "providers.models": "{n} model",
  "providers.custom": "Kendi sunucum",
  "providers.customShort": "Sunucum",
  "providers.notConfigured": "Ayarlanmadı",
  "providers.ollamaDown": "Ollama'ya ulaşılamıyor",
  "providers.modelMissing": "Model Ollama'da yok",
  "providers.noKey": "Anahtar yok",
  "providers.keySet": "Anahtar hazır",
  "providers.overridesNote": "{n} rol kendi modelini kullanıyor.",
  "providers.overridesLink": "Rolleri aç",

  // ----- Models -----
  "model.title": "Model",
  "model.hint":
    "Tüm rollerin varsayılan modeli. Test, henüz kaydetmediğiniz seçimi dener.",
  "model.label": "Model",
  "model.choose": "Model seçin",
  "model.effort": "Düşünme düzeyi",
  "model.effortDefault": "Varsayılan düzey",
  "model.effortSuffix": "düzey: {effort}",
  "model.defaultNamed": "Varsayılan ({model})",
  "model.cliDefault": "varsayılan model",
  "model.cliDefaultOption": "Varsayılan model",
  "model.cliChooses": "Varsayılan (seçimi programa bırak)",
  "model.other": "Başka bir model yaz…",
  "model.otherId": "Başka bir model kimliği yaz…",
  "model.otherLabel": "Model adı",
  "model.otherPlaceholder": "Modelin tam adı",
  "model.switchTitle": "Araştırmaları kim yürütsün?",
  "model.switchLabel": "Kullanılan model: {model}. Değiştir",
  "model.allSettings": "Tüm sağlayıcı ayarları",
  "effort.none": "Kapalı",
  "effort.minimal": "En az",
  "effort.low": "Düşük",
  "effort.medium": "Orta",
  "effort.high": "Yüksek",
  "effort.xhigh": "Çok yüksek",
  "effort.max": "En yüksek",

  "test.action": "Test et",
  "test.running": "Deneniyor…",
  "test.quotaNote": "Test, plan limitinizden çok az harcar.",
  "test.ok": "Çalışıyor ({time})",
  "test.sample": "Yanıt: {sample}",

  // ----- CLIs on this computer -----
  "cli.description":
    "Bu bilgisayarda kurulu {name} programını kendi hesabınızla çalıştırır. Uygulamaya anahtar girmezsiniz; çağrılar planınızın kullanım limitinden düşer.",
  "cli.description.opencode":
    "Bu bilgisayarda kurulu {name} programını ve orada bağladığınız sağlayıcıları kullanır. Uygulamaya anahtar girmezsiniz; kullanım, o sağlayıcılardaki planınıza veya hesabınıza yazılır.",
  "cli.state.checking": "Kontrol ediliyor…",
  "cli.state.not_installed": "Kurulu değil",
  "cli.state.signed_out": "Oturum açılmamış",
  "cli.state.ready": "Hazır",
  "cli.state.limit_reached": "Kullanım limiti doldu",
  "cli.state.error": "Kontrol başarısız",
  "cli.state.unreachable": "Docker içinde kullanılamıyor",
  "cli.checkAgain": "Yeniden kontrol et",
  "cli.checking": "Kontrol ediliyor…",
  "cli.checkFailed": "Kontrol edilemedi",
  "cli.version": "sürüm {version}",
  "cli.plan": "{plan} planı",
  "cli.activeButDown":
    "Araştırmalar şu anda bu sağlayıcıya ayarlı. Yukarıdaki sorunu giderin ya da başka bir sağlayıcı seçin.",
  "cli.help.install":
    "{name} bu bilgisayarda bulunamadı. Kurmak için terminalde şu komutu çalıştırın:",
  "cli.help.signIn":
    "{name} kurulu, ama oturum açılmamış. Terminalde şu komutu çalıştırıp girişi tamamlayın:",
  "cli.help.signInNote":
    "Bu pencereye döndüğünüzde durum yeniden kontrol edilir.",
  "cli.help.unreachable":
    "Bu programlar, uygulamanın sunucusunun çalıştığı bilgisayarda çalışır. Sunucu şu anda Docker içinde ve bilgisayarınızdaki programları göremiyor. Kullanmak için uygulamayı Docker olmadan, doğrudan bilgisayarınızda çalıştırın.",
  "cli.help.limit":
    "Limit yenilenene kadar yeni çağrı yapılamaz. Beklemek istemezseniz başka bir sağlayıcı seçin.",
  "cli.help.error": "{name} bulundu, ama yanıt vermedi.",
  "cli.advanced": "Gelişmiş",
  "cli.usedPath": "Kullanılan dosya:",
  "cli.customPath": "Program yolu",
  "cli.customPathHint":
    "Program otomatik bulunamıyorsa tam yolunu yazın. Boş bırakırsanız bilinen konumlarda aranır.",
  "cli.configDir": "Ayar klasörü",
  "cli.configDirHint":
    "Ayarları ve oturumu başka bir klasörde tutuyorsanız yazın. Boş bırakırsanız programın kendi varsayılanı kullanılır.",
  "cli.searchedPaths": "Aranan konumlar",

  "limits.title": "Kalan kullanım",
  "limits.left": "{percent} kaldı",
  "limits.resetsIn": "Yenilenme: {duration} sonra ({time})",
  "limits.window.five_hour": "5 saatlik",
  "limits.window.seven_day": "Haftalık",
  "limits.window.seven_day_opus": "Haftalık (Opus)",
  "limits.window.seven_day_sonnet": "Haftalık (Sonnet)",
  "limits.window.session": "Oturum",
  "limits.window.weekly": "Haftalık",
  "limits.window.monthly": "Aylık",

  // ----- Ollama -----
  "ollama.description":
    "Modeli kendi bilgisayarınızda çalıştırır. Metinler dışarı çıkmaz, anahtar gerekmez.",
  "ollama.off": "Ollama kapalı",
  "ollama.offShort": "Kapalı",
  "ollama.connected": "Bağlı, {n} model var",
  "ollama.downHint":
    "Ollama'yı ollama.com adresinden kurup başlatın, sonra bir model indirin. Bilgisayarınıza uygun model:",
  "ollama.connectFirst": "Önce Ollama'yı çalıştırıp bir model indirin.",
  "ollama.enable": "Ollama'yı kullan",
  "ollama.enableHint":
    "Kapalıysa Ollama aranmaz. Açıksa bulut sağlayıcısı yanıt vermediğinde yedek olarak da kullanılabilir; böyle bir geçiş olursa bildirilir.",
  "ollama.url": "Ollama adresi",
  "ollama.autoModel": "Otomatik (belleğe göre)",
  "ollama.fits": "Bu bilgisayara uygun modeller",
  "ollama.hardware": "{ram} GB bellek ({free} GB boş), {cpu} çekirdek",
  "ollama.recommended": "önerilen",

  // ----- Self-hosted endpoint -----
  "custom.description":
    "LM Studio, llama.cpp, vLLM gibi OpenAI uyumlu bir sunucuya bağlanır.",
  "custom.url": "Sunucu adresi",
  "custom.urlHint": "Adres genellikle /v1 ile biter.",
  "custom.model": "Model adı",
  "custom.key": "API anahtarı (isteğe bağlı)",
  "custom.keyStored":
    "Kayıtlı bir anahtar var. Değiştirmek için yenisini yazın.",
  "custom.saveFirst": "Önce adresi ve model adını kaydedin.",

  // ----- Cloud keys and the vault -----
  "cloud.description":
    "API anahtarınızla çalışır; kullanım, sağlayıcıdaki hesabınıza ücret olarak yansır.",
  "cloud.key": "API anahtarı",
  "cloud.replaceKey": "Yeni API anahtarı",
  "cloud.keyHint": "Anahtar önce sınanır, sonra şifreli kasada saklanır.",
  "cloud.verify": "Doğrula ve kaydet",
  "cloud.verifying": "Doğrulanıyor…",
  "cloud.keyStored": "Anahtar kasada kayıtlı",
  "cloud.keyFromEnv": "Anahtar .env dosyasından geliyor",
  "cloud.removeKey": "Anahtarı sil",
  "cloud.notStored": "Anahtar kaydedilmedi.",
  "cloud.modelHint": "Boş bırakırsanız {model} kullanılır.",

  "vault.title": "Anahtar kasası",
  "vault.description":
    "API anahtarları bu bilgisayarda, ana parolanızla şifrelenerek saklanır. Claude Code, Codex ve OpenCode için kasa gerekmez.",
  "vault.new": "Kasa oluşturulmadı",
  "vault.newHint":
    "Anahtarlarınızı şifrelemek için bir ana parola belirleyin. Parola hiçbir yere kaydedilmez; uygulama her yeniden başladığında bir kez girmeniz gerekir.",
  "vault.locked": "Kasa kilitli",
  "vault.lockedHint":
    "Kayıtlı anahtarları kullanmak için ana parolanızı girin.",
  "vault.unlocked": "Kasa açık",
  "vault.unlockedHint":
    "Anahtarlar kullanılabilir. Uygulama yeniden başlayınca kasa kilitlenir.",
  "vault.password": "Ana parola",
  "vault.repeat": "Ana parola (tekrar)",
  "vault.oldPassword": "Mevcut parola",
  "vault.newPassword": "Yeni parola",
  "vault.create": "Kasayı oluştur",
  "vault.unlock": "Kilidi aç",
  "vault.lock": "Kilitle",
  "vault.change": "Parolayı değiştir",
  "vault.reset": "Kasayı sıfırla",
  "vault.resetConfirm":
    "Kayıtlı tüm anahtarlar kalıcı olarak silinecek. Devam edilsin mi?",
  "vault.wrongPassword": "Parola yanlış.",
  "vault.mismatch": "Parolalar aynı değil.",
  "vault.tooShort": "Parola en az {n} karakter olmalı.",
  "vault.corrupt":
    "Şu anahtarlar okunamadı, yeniden girmeniz gerekiyor: {names}",
  "vault.open": "Kasayı aç",
  "vault.manage": "Kasayı yönet",
  "vault.neededForKey":
    "Anahtarı saklamak için önce anahtar kasasını oluşturun.",
  "vault.neededLocked": "Anahtarı saklamak için önce kasanın kilidini açın.",

  // ----- Roles -----
  "roles.intro":
    "Bir araştırma, farklı işler yapan rollere bölünür. Hepsi aynı modeli kullanabilir ya da işe göre ayrılabilir.",
  "roles.default": "Varsayılan model",
  "roles.defaultHint": "Kendine ait bir modeli olmayan her rol bunu kullanır.",
  "roles.presets": "Hazır dağılımlar",
  "roles.presetsHint":
    "Seçtiğiniz programın modellerini işlerin ağırlığına göre dağıtır.",
  "roles.presetCli": "Dağılımın programı",
  "roles.preset.same": "Hepsi aynı",
  "roles.preset.sameHint": "Her rol varsayılan modeli kullanır.",
  "roles.preset.balanced": "Dengeli",
  "roles.preset.balancedHint":
    "Planlama hafif modelde, yazım ve doğrulama güçlü modelde.",
  "roles.preset.best": "En iyi",
  "roles.preset.bestHint":
    "Her iş en güçlü modelde. Limitinizi en hızlı bu harcar.",
  "roles.preset.economical": "Ekonomik",
  "roles.preset.economicalHint":
    "Her iş hafif modellerde. Limitiniz en uzun böyle dayanır.",
  "roles.customise": "Rol bazında özelleştir",
  "roles.overridden": "{n}/{total} özel",
  "roles.inherit": "Varsayılan ({model})",
  "roles.modelFor": "{role} modeli",
  "roles.effortFor": "{role} düşünme düzeyi",
  "roles.unavailable": "Şu anda kullanılamaz: {reason}",
  "roles.about.planner": "Soruyu alt sorulara böler.",
  "roles.about.moderator": "Eksik kalan açıları bulur, ek tur açar.",
  "roles.about.synthesizer": "Raporu yazar.",
  "roles.about.verifier": "İddiaları kaynak metniyle karşılaştırır.",
  "roles.about.repo_planner": "Depo aramasının sorgularını hazırlar.",
  "roles.about.repo_explainer": "Bulunan depoları açıklar ve karşılaştırır.",

  // ----- Research defaults, sources, usage -----
  "research.settingsIntro":
    "Yeni araştırmaların başlangıç değerleri. Derinliği ve plan onayını her araştırmada ayrıca değiştirebilirsiniz.",
  "research.defaultDepth": "Varsayılan derinlik",
  "research.reconnecting": "Bağlantı koptu, yeniden bağlanılıyor…",
  "sources.intro":
    "Araştırmalarda taranan kaynaklar. Anahtar isteyenler .env dosyasından açılır.",
  "sources.academic": "Akademik",
  "sources.web": "Web",
  "sources.on": "Açık",
  "sources.off": "Kapalı",
  "sources.needsKey": "Anahtar gerekli",
  "usage.intro":
    "Bu bilgisayardaki programların bildirdiği plan limitleri. Program dışındaki kullanımınız da buna dahildir.",
  "usage.checked": "{ago} kontrol edildi",
  "usage.inPlan": "planınıza dahil",

  "repo.token": "Token",
  "repo.tokenRemove": "Token'ı sil",
  "repo.programmingLanguage": "Programlama dili",
  "repo.signal.relevance": "İlgi",
  "repo.signal.popularity": "Popülerlik",
  "repo.signal.momentum": "İvme",
  "repo.signal.activity": "Etkinlik",
  "repo.signal.health": "Sağlık",

  // ----- First run -----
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

  "banner.useCli": "{name} ile devam et",
  "banner.cliReady":
    "{name} bu bilgisayarda hazır. Kendi hesabınızla çalışır ve planınızın limitinden harcar.",
  "banner.addModel": "Araştırma ve depo açıklamaları için bir model gerekli.",
  "banner.openSettings": "Ayarları aç",

  "home.startFailed": "Araştırma başlatılamadı",
  "home.quotaHint":
    "Bu derinlik çok sayıda model çağrısı yapar ve {name} limitinizden hissedilir ölçüde harcar.",
  "home.quotaLeft": "Kalan ({limit}): {percent}.",
  "home.quotaReached":
    "{name} kullanım limitiniz dolu. Araştırma, limit yenilenene kadar duraklar.",

  // ----- Paused and failed runs -----
  "pause.label": "Araştırma duraklatıldı",
  "pause.title.auth": "Yeniden oturum açmanız gerekiyor",
  "pause.title.rate_limit": "Kullanım limitine ulaşıldı",
  "pause.title.not_installed": "Program bulunamadı",
  "pause.title.unavailable": "Şu anda ulaşılamıyor",
  "pause.title.interrupted": "Araştırma yarıda kaldı",
  "pause.body.auth":
    "Araştırma duraklatıldı, toplananlar duruyor. Giriş yaptıktan sonra kaldığı yerden devam eder.",
  "pause.body.rate_limit":
    "Araştırma duraklatıldı, toplananlar duruyor. Limit yenilenince devam edin ya da şimdi başka bir sağlayıcıya geçin.",
  "pause.body.not_installed":
    "Araştırma duraklatıldı, toplananlar duruyor. Programı kurun ya da başka bir sağlayıcıya geçin.",
  "pause.body.unavailable":
    "Araştırma duraklatıldı, toplananlar duruyor. Biraz sonra yeniden deneyin ya da başka bir sağlayıcıya geçin.",
  "pause.body.interrupted":
    "Uygulama araştırma sürerken kapandı. Toplananlar duruyor, kaldığı yerden devam edebilirsiniz.",
  "pause.resume": "Devam et",
  "pause.switch": "Bununla devam et",
  "pause.switchLabel": "Başka bir sağlayıcı",
  "pause.fixed": "{name} hazır görünüyor. Devam edebilirsiniz.",
  "pause.resumeFailed": "Devam ettirilemedi",
  "warnings.more": "{n} uyarı daha",
};

export const en: Dict = {
  "nav.main": "Main menu",
  "nav.language": "Interface language",

  "common.copy": "Copy",
  "common.copyFailed": "Could not copy",
  "common.copyCommand": "Copy command: {command}",
  "common.networkError":
    "The server cannot be reached. Check that the app is still running.",

  "status.created": "Created",
  "status.planning": "Planning",
  "status.connecting": "Connecting",
  "status.paused": "Paused",
  "status.done": "Done",

  "time.d": "d",
  "time.h": "h",
  "time.m": "min",
  "time.seconds": "{n} s",
  "time.ago": "{duration} ago",
  "time.justNow": "just now",

  "llmError.auth": "Sign-in or key problem",
  "llmError.rate_limit": "Usage limit reached",
  "llmError.timeout": "No answer in time",
  "llmError.not_installed": "Not installed",
  "llmError.unavailable": "Cannot be reached right now",
  "llmError.bad_request": "The request was rejected",
  "llmError.server": "Error on the provider's side",
  "llmError.unknown": "No answer",

  "settings.section.providers": "Providers",
  "settings.section.roles": "Roles",
  "settings.section.research": "Research",
  "settings.section.sources": "Sources",
  "settings.section.usage": "Usage",
  "settings.loadFailed": "Settings could not be loaded",
  "settings.saveFailed": "Not saved",
  "settings.unsaved": "Unsaved changes",
  "settings.discard": "Discard",
  "settings.saveChoice": "Save choice",
  "settings.resetDefaults": "Reset to defaults",

  "providers.intro":
    "Choose which AI runs your research. Claude Code, Codex and OpenCode on this computer need no API key.",
  "providers.current": "Research runs on",
  "providers.auto": "Automatic",
  "providers.autoShort": "cloud, server, Ollama",
  "providers.autoHint":
    "Automatic tries a cloud provider with an API key, then your own server, then Ollama. It never uses Claude Code, Codex or OpenCode, so your subscription is not spent without asking.",
  "providers.group.computer": "On this computer",
  "providers.group.local": "Local servers",
  "providers.group.cloud": "Cloud (API key)",
  "providers.back": "All providers",
  "providers.inUse": "In use",
  "providers.inUseLong": "In use for research",
  "providers.use": "Use for research",
  "providers.connection": "Connection",
  "providers.models": "{n} models",
  "providers.custom": "My own server",
  "providers.customShort": "My server",
  "providers.notConfigured": "Not set up",
  "providers.ollamaDown": "Ollama cannot be reached",
  "providers.modelMissing": "Model is not in Ollama",
  "providers.noKey": "No key",
  "providers.keySet": "Key ready",
  "providers.overridesNote": "Roles with a model of their own: {n}.",
  "providers.overridesLink": "Open roles",

  "model.title": "Model",
  "model.hint":
    "The default for every role. Test tries your choice before you save it.",
  "model.label": "Model",
  "model.choose": "Choose a model",
  "model.effort": "Reasoning effort",
  "model.effortDefault": "Default effort",
  "model.effortSuffix": "{effort} effort",
  "model.defaultNamed": "Default ({model})",
  "model.cliDefault": "default model",
  "model.cliDefaultOption": "Default model",
  "model.cliChooses": "Default (let the program decide)",
  "model.other": "Type another model…",
  "model.otherId": "Type another model id…",
  "model.otherLabel": "Model name",
  "model.otherPlaceholder": "Full name of the model",
  "model.switchTitle": "What should run your research?",
  "model.switchLabel": "Model in use: {model}. Change",
  "model.allSettings": "All provider settings",
  "effort.none": "Off",
  "effort.minimal": "Minimal",
  "effort.low": "Low",
  "effort.medium": "Medium",
  "effort.high": "High",
  "effort.xhigh": "Very high",
  "effort.max": "Maximum",

  "test.action": "Test",
  "test.running": "Testing…",
  "test.quotaNote": "A test uses a little of your plan's limits.",
  "test.ok": "It works ({time})",
  "test.sample": "Answer: {sample}",

  "cli.description":
    "Runs the {name} installed on this computer with your own account. You enter no key here; calls use your plan's limits.",
  "cli.description.opencode":
    "Runs the {name} installed on this computer with the providers you connected there. You enter no key here; usage counts against your plan or account with those providers.",
  "cli.state.checking": "Checking…",
  "cli.state.not_installed": "Not installed",
  "cli.state.signed_out": "Signed out",
  "cli.state.ready": "Ready",
  "cli.state.limit_reached": "Usage limit reached",
  "cli.state.error": "Check failed",
  "cli.state.unreachable": "Not available in Docker",
  "cli.checkAgain": "Check again",
  "cli.checking": "Checking…",
  "cli.checkFailed": "The check did not go through",
  "cli.version": "version {version}",
  "cli.plan": "{plan} plan",
  "cli.activeButDown":
    "Research is set to use this provider. Fix the problem above or choose another provider.",
  "cli.help.install":
    "{name} was not found on this computer. To install it, run this in a terminal:",
  "cli.help.signIn":
    "{name} is installed but signed out. Run this in a terminal and finish signing in:",
  "cli.help.signInNote":
    "The status is checked again when you return to this window.",
  "cli.help.unreachable":
    "These programs run on the computer that hosts this app's server. The server is running inside Docker and cannot see the programs on your computer. To use them, run the app directly on your computer, without Docker.",
  "cli.help.limit":
    "No new calls are possible until the limit resets. If you would rather not wait, choose another provider.",
  "cli.help.error": "{name} was found but did not answer.",
  "cli.advanced": "Advanced",
  "cli.usedPath": "File in use:",
  "cli.customPath": "Program path",
  "cli.customPathHint":
    "Enter the full path if the program is not found automatically. Leave empty to search the usual places.",
  "cli.configDir": "Settings folder",
  "cli.configDirHint":
    "Fill in if you keep its settings and sign-in in another folder. Leave empty for the program's own default.",
  "cli.searchedPaths": "Places searched",

  "limits.title": "Usage left",
  "limits.left": "{percent} left",
  "limits.resetsIn": "Resets in {duration} ({time})",
  "limits.window.five_hour": "5-hour",
  "limits.window.seven_day": "Weekly",
  "limits.window.seven_day_opus": "Weekly (Opus)",
  "limits.window.seven_day_sonnet": "Weekly (Sonnet)",
  "limits.window.session": "Session",
  "limits.window.weekly": "Weekly",
  "limits.window.monthly": "Monthly",

  "ollama.description":
    "Runs the model on your own computer. Your text stays there and no key is needed.",
  "ollama.off": "Ollama is turned off",
  "ollama.offShort": "Off",
  "ollama.connected": "Connected, models: {n}",
  "ollama.downHint":
    "Install Ollama from ollama.com, start it, then download a model. One that suits this computer:",
  "ollama.connectFirst": "Start Ollama and download a model first.",
  "ollama.enable": "Use Ollama",
  "ollama.enableHint":
    "When off, Ollama is not looked for. When on, it can also stand in if a cloud provider fails; you are told when that happens.",
  "ollama.url": "Ollama address",
  "ollama.autoModel": "Automatic (by memory)",
  "ollama.fits": "Models that suit this computer",
  "ollama.hardware": "{ram} GB memory ({free} GB free), {cpu} cores",
  "ollama.recommended": "recommended",

  "custom.description":
    "Connects to an OpenAI-compatible server such as LM Studio, llama.cpp or vLLM.",
  "custom.url": "Server address",
  "custom.urlHint": "It usually ends with /v1.",
  "custom.model": "Model name",
  "custom.key": "API key (optional)",
  "custom.keyStored": "A key is stored. Type a new one to replace it.",
  "custom.saveFirst": "Save the address and model name first.",

  "cloud.description":
    "Works with your API key; usage is billed to your account with the provider.",
  "cloud.key": "API key",
  "cloud.replaceKey": "New API key",
  "cloud.keyHint":
    "The key is tested first, then stored in the encrypted vault.",
  "cloud.verify": "Verify and save",
  "cloud.verifying": "Verifying…",
  "cloud.keyStored": "Key stored in the vault",
  "cloud.keyFromEnv": "Key comes from the .env file",
  "cloud.removeKey": "Delete key",
  "cloud.notStored": "The key was not stored.",
  "cloud.modelHint": "Leave empty to use {model}.",

  "vault.title": "Key vault",
  "vault.description":
    "API keys are stored on this computer, encrypted with your master password. Claude Code, Codex and OpenCode do not need the vault.",
  "vault.new": "No vault yet",
  "vault.newHint":
    "Choose a master password to encrypt your keys. It is not saved anywhere; you enter it once each time the app restarts.",
  "vault.locked": "Vault locked",
  "vault.lockedHint": "Enter your master password to use the stored keys.",
  "vault.unlocked": "Vault unlocked",
  "vault.unlockedHint":
    "Your keys can be used. The vault locks when the app restarts.",
  "vault.password": "Master password",
  "vault.repeat": "Master password (again)",
  "vault.oldPassword": "Current password",
  "vault.newPassword": "New password",
  "vault.create": "Create vault",
  "vault.unlock": "Unlock",
  "vault.lock": "Lock",
  "vault.change": "Change password",
  "vault.reset": "Reset vault",
  "vault.resetConfirm": "All stored keys will be deleted for good. Continue?",
  "vault.wrongPassword": "Wrong password.",
  "vault.mismatch": "The passwords do not match.",
  "vault.tooShort": "The password needs at least {n} characters.",
  "vault.corrupt":
    "These keys could not be read and must be entered again: {names}",
  "vault.open": "Open vault",
  "vault.manage": "Manage vault",
  "vault.neededForKey": "To store a key, create the key vault first.",
  "vault.neededLocked": "To store a key, unlock the vault first.",

  "roles.intro":
    "Research is split into roles that do different jobs. They can all use one model, or each the one that suits its job.",
  "roles.default": "Default model",
  "roles.defaultHint": "Used by every role without a model of its own.",
  "roles.presets": "Presets",
  "roles.presetsHint":
    "Spreads the models of the chosen program by how demanding each job is.",
  "roles.presetCli": "Program for the preset",
  "roles.preset.same": "Same for all",
  "roles.preset.sameHint": "Every role uses the default model.",
  "roles.preset.balanced": "Balanced",
  "roles.preset.balancedHint":
    "Planning on a light model, writing and checking on a strong one.",
  "roles.preset.best": "Best",
  "roles.preset.bestHint":
    "Every job on the strongest model. Uses up your limits fastest.",
  "roles.preset.economical": "Economical",
  "roles.preset.economicalHint":
    "Every job on light models. Makes your limits last longest.",
  "roles.customise": "Customise per role",
  "roles.overridden": "{n}/{total} customised",
  "roles.inherit": "Default ({model})",
  "roles.modelFor": "Model for {role}",
  "roles.effortFor": "Reasoning effort for {role}",
  "roles.unavailable": "Cannot be used right now: {reason}",
  "roles.about.planner": "Splits the question into sub-questions.",
  "roles.about.moderator": "Finds missing angles and opens extra rounds.",
  "roles.about.synthesizer": "Writes the report.",
  "roles.about.verifier": "Checks claims against the source text.",
  "roles.about.repo_planner": "Prepares the queries for repo search.",
  "roles.about.repo_explainer": "Explains and compares the repos found.",

  "research.settingsIntro":
    "Starting values for new research. You can still change depth and plan approval each time.",
  "research.defaultDepth": "Default depth",
  "research.reconnecting": "Connection lost, reconnecting…",
  "sources.intro":
    "Where research looks. Sources that need a key are turned on in the .env file.",
  "sources.academic": "Academic",
  "sources.web": "Web",
  "sources.on": "On",
  "sources.off": "Off",
  "sources.needsKey": "Needs a key",
  "usage.intro":
    "Plan limits reported by the programs on this computer. They include what you use outside this app.",
  "usage.checked": "checked {ago}",
  "usage.inPlan": "included in your plan",

  "repo.token": "Token",
  "repo.tokenRemove": "Delete token",
  "repo.programmingLanguage": "Programming language",
  "repo.signal.relevance": "Relevance",
  "repo.signal.popularity": "Popularity",
  "repo.signal.momentum": "Momentum",
  "repo.signal.activity": "Activity",
  "repo.signal.health": "Health",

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

  "banner.useCli": "Continue with {name}",
  "banner.cliReady":
    "{name} is ready on this computer. It runs with your own account and uses your plan's limits.",
  "banner.addModel": "Research and repo explanations need a model.",
  "banner.openSettings": "Open settings",

  "home.startFailed": "Research could not be started",
  "home.quotaHint":
    "This depth makes many model calls and uses a noticeable share of your {name} limits.",
  "home.quotaLeft": "Left ({limit}): {percent}.",
  "home.quotaReached":
    "Your {name} usage limit is reached. Research will pause until it resets.",

  "pause.label": "Research paused",
  "pause.title.auth": "You need to sign in again",
  "pause.title.rate_limit": "Usage limit reached",
  "pause.title.not_installed": "Program not found",
  "pause.title.unavailable": "Cannot be reached right now",
  "pause.title.interrupted": "Research was interrupted",
  "pause.body.auth":
    "Research is paused and everything collected so far is kept. After you sign in, it continues where it stopped.",
  "pause.body.rate_limit":
    "Research is paused and everything collected so far is kept. Continue after the limit resets, or switch to another provider now.",
  "pause.body.not_installed":
    "Research is paused and everything collected so far is kept. Install the program or switch to another provider.",
  "pause.body.unavailable":
    "Research is paused and everything collected so far is kept. Try again in a while or switch to another provider.",
  "pause.body.interrupted":
    "The app closed while research was running. Everything collected so far is kept, and you can continue where it stopped.",
  "pause.resume": "Continue",
  "pause.switch": "Continue with this",
  "pause.switchLabel": "Another provider",
  "pause.fixed": "{name} looks ready. You can continue.",
  "pause.resumeFailed": "Could not continue",
  "warnings.more": "{n} more warnings",
};
