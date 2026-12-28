import { messages } from "./messages";

// Second opinion, integrity, scope, estimates, MCP and updates.
export const features = messages({
  tr: {
    "opinion.title": "İkinci görüş",
    "opinion.homeHint":
      "Rapor bitince başka bir model iddiaları kaynaklarla yeniden karşılaştırır",
    "opinion.offer":
      "Başka bir model bu raporun iddialarını kaynaklarla yeniden karşılaştırabilir.",
    "opinion.get": "İkinci görüş al",
    "opinion.model": "Denetleyecek model",
    "opinion.start": "Denetimi başlat",
    "opinion.startFailed": "Denetim başlatılamadı",
    "opinion.sends.cli":
      "İddialar ve kaynaklardan alıntılar {name} ile {vendor} sunucularına gönderilir. Denetim, {name} planınızın limitini kullanır.",
    "opinion.sends.opencode":
      "İddialar ve kaynaklardan alıntılar, OpenCode ile seçtiğiniz modelin sağlayıcısına gönderilir. Denetim, o sağlayıcıdaki limitinizi veya bakiyenizi kullanır.",
    "opinion.sends.cloud":
      "İddialar ve kaynaklardan alıntılar {name} sunucularına gönderilir. Denetim, API anahtarınızın kullanımına yazılır.",
    "opinion.sends.custom":
      "İddialar ve kaynaklardan alıntılar, ayarladığınız özel uç noktaya gönderilir.",
    "opinion.sends.ollama":
      "Denetim kendi Ollama sunucunuzda yapılır, bir model sağlayıcısına hiçbir şey gönderilmez.",
    "opinion.sameVendor":
      "Bu model, raporu yazan modelle aynı şirketin ve aynı hataları yapabilir. Başka bir şirketin modeli daha güçlü bir denetim olur.",
    "opinion.noModel": "Şu anda ikinci görüş verebilecek bir model yok.",
    "opinion.openSettings": "Sağlayıcıları aç",
    "opinion.notProof":
      "İki modelin aynı sonuca varması kanıt değildir: ikisi de aynı kaynağı yanlış okuyabilir.",
    "opinion.running": "{name} iddiaları denetliyor",
    "opinion.split":
      "Denetlenen {total} iddianın {n} tanesinde görüş ayrılığı var",
    "opinion.noSplit": "Denetlenen {total} iddiada görüş ayrılığı yok",
    "opinion.failed": "İkinci görüş tamamlanamadı",
    "opinion.nAgreed": "aynı görüş: {n}",
    "opinion.nSplit": "farklı görüş: {n}",
    "opinion.nUndecided": "karşılaştırılamayan: {n}",
    "opinion.show": "İddiaları göster",
    "opinion.again": "Yeniden denetle",
    "opinion.claims": "Denetlenen iddialar",
    "opinion.first": "İlk denetim",
    "opinion.noVerdict": "Karar yok",
    "opinion.group.split": "Görüş ayrılığı",
    "opinion.group.undecided": "Karşılaştırılamayan",
    "opinion.group.agree": "Aynı görüş",
    "opinion.group.unchecked": "Denetlenmeyen",
    "opinion.cancel": "Vazgeç",
    "opinion.stopped": "İkinci görüş tamamlanmadan durduruldu.",
    "opinion.noOther":
      "İkinci görüş için başka bir şirketin modeli yok. API anahtarı ekleyin, başka bir CLI ile giriş yapın veya modeli kendiniz seçin.",
    "opinion.already": "Bu rapor için bir ikinci görüş zaten hazırlanıyor.",
    "opinion.noClaims": "Bu raporda denetlenecek atıflı bir iddia yok.",

    "integrity.retracted": "Geri çekildi",
    "integrity.concern": "Endişe bildirimi",
    "integrity.corrected": "Düzeltildi",
    "integrity.none": "Geri çekme bildirimi bulunamadı",
    "integrity.notChecked": "Geri çekilip çekilmediği denetlenmedi",
    "integrity.openNotice": "Bildirimi aç",
    "integrity.banner": "Bu rapor geri çekilmiş bir yayına atıf yapıyor",
    "integrity.advice":
      "Bu yayına dayanan cümlelere, başka bir kaynak desteklemedikçe güvenmeyin.",
    "integrity.bannerMild": "Atıf yapılan bazı yayınlar hakkında bildirim var",
    "integrity.adviceMild":
      "Bildirimin bu rapordaki cümleleri etkileyip etkilemediğine bakın.",
    "integrity.coverage":
      "{total} yayından {n} tanesinin geri çekilip çekilmediği denetlenmedi.",

    "scope.title": "Arama kapsamı",
    "scope.everything": "Sınır yok",
    "scope.kinds": "Kaynak türü",
    "scope.kind.both": "Web ve akademik",
    "scope.kind.web": "Yalnızca web",
    "scope.kind.academic": "Yalnızca akademik",
    "scope.only.web": "Yalnızca web kaynakları",
    "scope.only.academic": "Yalnızca akademik kaynaklar",
    "scope.include": "Yalnızca bu siteler",
    "scope.exclude": "Bu siteler hariç",
    "scope.onlyOn": "Yalnızca {list}",
    "scope.notOn": "{list} hariç",
    "scope.domainPlaceholder": "ornek.com",
    "scope.remove": "{domain} adresini çıkar",
    "scope.since": "Bu tarihten itibaren",
    "scope.until": "Bu tarihe kadar",
    "scope.sinceDate": "{from} ve sonrası",
    "scope.untilDate": "{to} ve öncesi",
    "scope.between": "{from} – {to}",
    "scope.badDomain": "“{text}” bir site adresi değil. Örnek: ornek.com",
    "scope.inOther": "{domain} diğer listede var. Önce oradan çıkarın.",
    "scope.bothLists": "Aynı site iki listede birden olamaz.",
    "scope.badRange": "Başlangıç tarihi bitiş tarihinden sonra.",
    "scope.clear": "Kapsamı temizle",
    "scope.fix": "Önce arama kapsamındaki hatayı düzeltin.",
    "scope.undated": "Tarihi bilinmeyen sayfalar elenmez, geride sıralanır.",

    "estimate.calls": "Yaklaşık {n} model çağrısı",
    "estimate.tokens": "{n} token",
    "estimate.history": "Önceki araştırmalarınıza göre ({n}).",
    "estimate.preset": "Derinliğe göre kaba bir tahmin.",
    "estimate.left": "{name}, {limit}: {percent} kaldı.",

    "mcp.title": "Claude Code, Codex ve OpenCode içinden kullanın",
    "mcp.intro":
      "Kodlama aracınız bu uygulamayı MCP sunucusu olarak ekleyince araştırma başlatabilir ve raporları okuyabilir.",
    "mcp.prerequisite": "Bağlanmadan önce",
    "mcp.unavailable": "MCP sunucusu şu anda kullanılamıyor",
    "mcp.connect": "Aracınıza ekleyin",
    "mcp.connectHint":
      "Kullandığınız araç için komutu bir kez çalıştırın veya ayarı kopyalayın.",
    "mcp.runCommand": "Terminalde çalıştırın:",
    "mcp.config": "Yapılandırma dosyasına ekleyin:",
    "mcp.orConfig": "Ya da yapılandırma dosyasına ekleyin:",
    "mcp.copyConfig": "{name} yapılandırmasını kopyala",
    "mcp.noSetup": "Bu araç için hazır bir kurulum yok.",
    "mcp.tools": "Aracın kullanabilecekleri",
    "mcp.toolsHint": "Açıklamalar aracın okuduğu metinlerdir ve İngilizcedir.",

    "version.current": "Sürüm {version}",
    "version.note": "Yeni sürüm yalnızca bu düğmeye basınca aranır.",
    "version.check": "Güncellemeleri denetle",
    "version.checking": "Denetleniyor",
    "version.latest": "Son sürümü kullanıyorsunuz.",
    "version.available": "{version} sürümü yayımlandı",
    "version.open": "Sürüm sayfası",
    "version.failed": "Güncellemeler denetlenemedi",
  },
  en: {

    "opinion.title": "Second opinion",
    "opinion.homeHint":
      "When the report is done, another model checks its claims against the sources again",
    "opinion.offer":
      "Another model can check the claims of this report against the sources again.",
    "opinion.get": "Get a second opinion",
    "opinion.model": "Model that checks",
    "opinion.start": "Start the check",
    "opinion.startFailed": "The check could not be started",
    "opinion.sends.cli":
      "The claims and excerpts of the sources are sent to {vendor} through {name}. The check uses the limits of your {name} plan.",
    "opinion.sends.opencode":
      "The claims and excerpts of the sources are sent through OpenCode to the provider of the chosen model. The check uses your limits or credit there.",
    "opinion.sends.cloud":
      "The claims and excerpts of the sources are sent to {name}. The check counts towards the usage of your API key.",
    "opinion.sends.custom":
      "The claims and excerpts of the sources are sent to the custom endpoint you set up.",
    "opinion.sends.ollama":
      "The check runs on your own Ollama server. Nothing is sent to a model provider.",
    "opinion.sameVendor":
      "This model comes from the same company as the one that wrote the report and may make the same mistakes. A model from another company is a stronger check.",
    "opinion.noModel": "No model can give a second opinion right now.",
    "opinion.openSettings": "Open providers",
    "opinion.notProof":
      "Two models agreeing is not proof: both can misread the same source.",
    "opinion.running": "{name} is checking the claims",
    "opinion.split": "The models disagree on {n} of {total} checked claims",
    "opinion.noSplit": "No disagreement on the {total} checked claims",
    "opinion.failed": "The second opinion could not be completed",
    "opinion.nAgreed": "agree: {n}",
    "opinion.nSplit": "disagree: {n}",
    "opinion.nUndecided": "could not be compared: {n}",
    "opinion.show": "Show the claims",
    "opinion.again": "Check again",
    "opinion.claims": "Checked claims",
    "opinion.first": "First check",
    "opinion.noVerdict": "No verdict",
    "opinion.group.split": "Disagreement",
    "opinion.group.undecided": "Could not be compared",
    "opinion.group.agree": "Same view",
    "opinion.group.unchecked": "Not checked",
    "opinion.cancel": "Cancel",
    "opinion.stopped": "The second opinion was stopped before it was finished.",
    "opinion.noOther":
      "No model from another company is available. Add an API key, sign in to another CLI or choose a model yourself.",
    "opinion.already":
      "A second opinion on this report is already being prepared.",
    "opinion.noClaims": "This report has no cited claims to check.",

    "integrity.retracted": "Retracted",
    "integrity.concern": "Expression of concern",
    "integrity.corrected": "Corrected",
    "integrity.none": "No retraction notice found",
    "integrity.notChecked": "Not checked for retractions",
    "integrity.openNotice": "Open the notice",
    "integrity.banner": "This report cites a retracted paper",
    "integrity.advice":
      "Do not rely on statements that cite it unless another source supports them.",
    "integrity.bannerMild": "There are notices about papers this report cites",
    "integrity.adviceMild":
      "See whether the notice affects the statements in this report.",
    "integrity.coverage":
      "{n} of {total} papers were not checked for retractions.",

    "scope.title": "Search scope",
    "scope.everything": "No limits",
    "scope.kinds": "Kind of source",
    "scope.kind.both": "Web and academic",
    "scope.kind.web": "Web only",
    "scope.kind.academic": "Academic only",
    "scope.only.web": "Web sources only",
    "scope.only.academic": "Academic sources only",
    "scope.include": "Only these sites",
    "scope.exclude": "Leave out these sites",
    "scope.onlyOn": "Only {list}",
    "scope.notOn": "Without {list}",
    "scope.domainPlaceholder": "example.com",
    "scope.remove": "Remove {domain}",
    "scope.since": "Published since",
    "scope.until": "Published until",
    "scope.sinceDate": "Since {from}",
    "scope.untilDate": "Until {to}",
    "scope.between": "{from} – {to}",
    "scope.badDomain": "“{text}” is not a site address. Example: example.com",
    "scope.inOther": "{domain} is in the other list. Remove it there first.",
    "scope.bothLists": "A site cannot be in both lists.",
    "scope.badRange": "The first date is after the last one.",
    "scope.clear": "Clear the scope",
    "scope.fix": "Fix the problem in the search scope first.",
    "scope.undated": "Pages without a known date are kept but rank lower.",

    "estimate.calls": "About {n} model calls",
    "estimate.tokens": "{n} tokens",
    "estimate.history": "Based on your earlier runs ({n}).",
    "estimate.preset": "A rough guess from the depth.",
    "estimate.left": "{name}, {limit}: {percent} left.",

    "mcp.title": "Use from Claude Code, Codex and OpenCode",
    "mcp.intro":
      "Add this app to your coding agent as an MCP server, and the agent can start research and read the reports.",
    "mcp.prerequisite": "Before you connect",
    "mcp.unavailable": "The MCP server is not available right now",
    "mcp.connect": "Add it to your agent",
    "mcp.connectHint":
      "Run the command for your agent once, or copy the configuration.",
    "mcp.runCommand": "Run in a terminal:",
    "mcp.config": "Add to the configuration file:",
    "mcp.orConfig": "Or add to the configuration file:",
    "mcp.copyConfig": "Copy the {name} configuration",
    "mcp.noSetup": "There is no ready-made setup for this agent.",
    "mcp.tools": "What the agent can use",
    "mcp.toolsHint": "These descriptions are what the agent reads.",

    "version.current": "Version {version}",
    "version.note": "Looks for a new version only when you press the button.",
    "version.check": "Check for updates",
    "version.checking": "Checking",
    "version.latest": "You have the latest version.",
    "version.available": "Version {version} is available",
    "version.open": "Release page",
    "version.failed": "Could not check for updates",
  },
});
