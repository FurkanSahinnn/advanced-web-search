import { messages } from "./messages";

// The About page.
export const about = messages({
  tr: {
    "about.title": "Advanced Web Search Nasıl Çalışır?",
    "about.intro":
      "Advanced Web Search, popülerlik sıralı aramanın ötesine geçer: çok-ajanlı bir motorla güncel, doğrulanmış ve yüksek kaliteli kaynakları tarar; her iddiayı kaynaklarla adversaryal biçimde sınar ve şeffaf, atıflı bir rapor üretir. Aşağıdaki akış şemaları, sistemin uçtan uca nasıl işlediğini gösterir.",
    "about.openSource":
      "Advanced Web Search açık kaynaklıdır ve MIT lisansıyla dağıtılır. Katkılar memnuniyetle karşılanır.",
    "about.tab.overview": "Genel Bakış",
    "about.tab.agents": "Çok-Ajan Akışı",
    "about.tab.repos": "Depo Keşfi",
    "about.tab.retrieval": "Retrieval",
    "about.tab.scoring": "Skorlama",
    "about.tab.architecture": "Mimari",
    "about.tab.features": "Özellikler",
    "about.tab.contribute": "Katkıda Bulun",
    "about.repos.title": "GitHub Depo Keşfi Akışı",
    "about.repos.caption":
      "Araştırma grafiğinden ayrı, hafif bir LangGraph akışı: niyet → keşif → zenginleştirme → sıralama → açıklama → karşılaştırma. Aynı runner/SSE/kalıcılık altyapısını yeniden kullanır.",
    "about.lifecycle.title": "İstek Yaşam Döngüsü",
    "about.lifecycle.caption":
      "Bir araştırma isteğinin arayüzden motora ve geri rapora kadar izlediği yol. Canlı olaylar SSE ile akar.",
    "about.agents.title": "Çok-Ajan Akışı",
    "about.agents.caption":
      "Sistemin kalbi: planlama, moderasyon, opsiyonel insan onayı, paralel araştırma, sıralama, gap döngüsü, sentez ve doğrulama.",
    "about.retrieval.title": "Retrieval Boru Hattı",
    "about.retrieval.caption":
      "Her alt-soru için sorgu genişletmeden çok-kaynaklı fan-out'a, hibrit aramaya ve 5-sinyalli skora kadar olan adımlar.",
    "about.scoring.title": "Kaynak Skorlaması",
    "about.scoring.caption":
      "Beş sinyal ağırlıklı olarak birleşip 0–100 arası bir eşleşme skoru üretir; eşik altı kaynaklar elenir.",
    "about.scoring.formula":
      "final = 0.40·İlgi + 0.15·Otorite + 0.15·Güncellik + 0.15·Atıf + 0.15·Kanıt (ağırlıklar Ayarlar'dan değiştirilebilir)",
    "about.scoring.signalsTitle": "Sinyaller ne anlama geliyor?",
    "about.architecture.title": "Mimari",
    "about.architecture.caption":
      "React arayüzü, FastAPI + LangGraph backend'i ve tek dosyalık SQLite veritabanı (ilişkisel + sqlite-vec + FTS5).",
    "about.features.title": "Özellikler",
    "about.feat.depth.title": "Derinlik ön ayarları",
    "about.feat.depth.desc": "Hızlı'dan Kapsamlı'ya tek tıkla derinlik seçimi.",
    "about.feat.hitl.title": "HITL plan onayı",
    "about.feat.hitl.desc":
      "Araştırma başlamadan alt-soruları düzenleyip onaylayın.",
    "about.feat.gap.title": "İteratif gap-döngüsü",
    "about.feat.gap.desc":
      "Eksik açılar tespit edilince yeni araştırma turu açılır.",
    "about.feat.snowball.title": "Atıf snowballing",
    "about.feat.snowball.desc":
      "Güçlü kaynakların atıf ağı üzerinden yeni kaynaklar bulunur.",
    "about.feat.bilingual.title": "Çift-dilli arama",
    "about.feat.bilingual.desc":
      "Sorgular TR↔EN genişletilerek daha geniş kapsam sağlanır.",
    "about.feat.transparent.title": "Şeffaf skorlama",
    "about.feat.transparent.desc":
      "Her kaynağın skoru, 'neden tutuldu' gerekçesi ve raporda atıf alıp almadığı görünür; rapordaki [n] işaretleri tam olarak ilgili kaynağa götürür.",
    "about.feat.verify.title": "Atıf doğrulama",
    "about.feat.verify.desc":
      "Her [n] atfı, kaynağın gerçek metniyle karşılaştırılır (embedding + LLM): destekleniyor / kısmen / desteklenmiyor / doğrulanamaz. Desteklenmeyen iddialar yeniden araştırmaya yönlendirilir; kesinlik puanı kaynakların iddiayı gerçekten desteklediği orana göre hesaplanır.",
    "about.feat.quality.title": "Kalite skorkartı",
    "about.feat.quality.desc":
      "Referanssız bir öz-değerlendirme: temellendirme, atıf hassasiyeti/kapsamı, yanıt-ilgisi ve kaynak çeşitliliği + genel skor — raporun yanında bir bakışta gösterilir.",
    "about.feat.crag.title": "Uyarlanır derinlik (CRAG)",
    "about.feat.crag.desc":
      "Her alt-soru, reranker güveniyle 'yeterli / belirsiz / zayıf' olarak notlanır (kaynak SAYISI yerine). Zayıf olanlara hedefli bir ek tur açılır; her şey yeterliyse tur bütçesi boşa harcanmadan döngü erken biter.",
    "about.feat.context.title": "Bağlamsal getirim",
    "about.feat.context.desc":
      "Her metin parçası, gömme + tam-metin indeksleme öncesi tek cümlelik kaynak bağlamıyla zenginleştirilir; böylece belgenin bağlamını yitiren bir parça bile eşleşir. Ham parça gösterim için ayrıca saklanır.",
    "about.feat.selfimprove.title": "Kendini iyileştiren",
    "about.feat.selfimprove.desc":
      "Self-refine (taslağı eleştirip düzeltir), reflexion ('neden desteklenmedi' notu → hedefli yeniden deneme) ve çekişmeli iddialarda daha güçlü bir modele yükseltme.",
    "about.feat.cost.title": "Maliyet & token şeffaflığı",
    "about.feat.cost.desc":
      "Koşu başına token ve maliyet izlenir ve ajan izinde gösterilir (yerel Ollama ile ücretsiz; bulut anahtarında tahmini $).",
    "about.feat.disagreement.title": "Anlaşmazlık tespiti",
    "about.feat.disagreement.desc":
      "Rapor, kaynakların çeliştiği veya belirsiz kaldığı noktaları ayrı bir bölümde açıkça gösterir.",
    "about.feat.diversity.title": "Kaynak çeşitliliği",
    "about.feat.diversity.desc":
      "Alan adı çeşitliliği ölçülür; kanıt tek bir alanda yoğunlaşınca eko-oda uyarısı verilir.",
    "about.feat.trail.title": "Araştırma izi",
    "about.feat.trail.desc":
      "Hangi sorguların atıldığı, kaç sonuç döndüğü ve hangi kaynakların tutulduğu/elendiği şeffafça izlenir.",
    "about.feat.ask.title": "Rapora sor",
    "about.feat.ask.desc":
      "Rapor bittikten sonra, yalnızca o çalışmanın topladığı kaynaklara dayalı takip soruları sorulur; cevaplar aynı [n] atıflarıyla gelir.",
    "about.feat.console.title": "Canlı terminal/konsol",
    "about.feat.console.desc":
      "Tüm ajan adımları gerçek zamanlı canlı konsolda akar.",
    "about.feat.hybrid.title": "Hibrit LLM",
    "about.feat.hybrid.desc":
      "Bulut API'leri ile yerel Ollama arasında geçiş yapın.",
    "about.feat.embedding.title": "Yerel çok-dilli embedding",
    "about.feat.embedding.desc":
      "bge-m3 ile cihaz üzerinde embedding ve reranking.",
    "about.feat.export.title": "Atıf & rapor dışa aktarma",
    "about.feat.export.desc":
      "BibTeX, RIS, Markdown, CSL-JSON ve yazdırılabilir HTML.",
    "about.feat.multilang.title": "Çoklu-dil rapor",
    "about.feat.multilang.desc":
      "Raporu seçtiğiniz bir veya birden fazla dilde, her biri paralel üretilerek alın.",
    "about.contribute.title": "Katkıda Bulun",
    "about.contribute.intro":
      "Advanced Web Search açık kaynaklı (MIT) bir projedir ve katkılarınızı bekliyoruz. Başlamak için:",
    "about.contribute.stack.title": "Teknoloji yığını",
    "about.contribute.stack.desc":
      "Frontend: React 19, Vite, Tailwind. Backend: Python, FastAPI, LangGraph, LiteLLM, fastembed (bge-m3). Veri: tek dosyalık SQLite + sqlite-vec + FTS5.",
    "about.contribute.layout.title": "Proje yapısı",
    "about.contribute.layout.desc":
      "backend/advanced_web_search/{graph/nodes, sources, retrieval, scoring, llm, api} · frontend/src",
    "about.contribute.dev.title": "Geliştirme ortamı",
    "about.contribute.dev.desc":
      "Geliştirme sunucusunu çalıştırın: python scripts/dev.py",
    "about.contribute.tests.title": "Testler",
    "about.contribute.tests.desc": "Testleri çalıştırın: pytest tests/",
    "about.contribute.ideas.title": "İlk katkı için fikirler",
    "about.contribute.idea1":
      "backend/advanced_web_search/sources/ içinde SourceProvider arayüzünü uygulayarak yeni bir kaynak sağlayıcı ekleyin.",
    "about.contribute.idea2":
      "graph/nodes altında yeni bir ajan düğümü ekleyin veya mevcut bir promptu iyileştirin.",
    "about.contribute.idea3":
      "i18n.ts'e yeni bir arayüz dili ekleyin ya da kaynak skorlamasını geliştirin.",
    "about.legend.title": "Şekil rehberi",
    "about.diagramFailed": "Şema çizilemedi: {error}",
  },
  en: {
    "about.title": "How Advanced Web Search Works",
    "about.intro":
      "Advanced Web Search goes beyond popularity-ranked search: a multi-agent engine scans current, verified, high-quality sources, adversarially tests every claim against its sources, and produces a transparent, cited report. The flow diagrams below show how the system works end to end.",
    "about.openSource":
      "Advanced Web Search is open source and MIT-licensed. Contributions are very welcome.",
    "about.tab.overview": "Overview",
    "about.tab.agents": "Multi-Agent Flow",
    "about.tab.repos": "Repo Discovery",
    "about.tab.retrieval": "Retrieval",
    "about.tab.scoring": "Scoring",
    "about.tab.architecture": "Architecture",
    "about.tab.features": "Features",
    "about.tab.contribute": "Contribute",
    "about.repos.title": "GitHub repo discovery flow",
    "about.repos.caption":
      "A lightweight LangGraph flow separate from the research graph: intent → discovery → enrich → rank → explain → compare. Reuses the same runner/SSE/persistence infra.",
    "about.lifecycle.title": "Request lifecycle",
    "about.lifecycle.caption":
      "The path a research request takes from the UI to the engine and back as a report. Live events stream over SSE.",
    "about.agents.title": "Multi-agent flow",
    "about.agents.caption":
      "The heart of the system: planning, moderation, optional human approval, parallel research, ranking, the gap loop, synthesis and verification.",
    "about.retrieval.title": "Retrieval pipeline",
    "about.retrieval.caption":
      "For each sub-question: from query expansion to multi-source fan-out, hybrid search and the 5-signal score.",
    "about.scoring.title": "Source scoring",
    "about.scoring.caption":
      "Five signals combine, weighted, into a 0–100 match score; sources below the threshold are dropped.",
    "about.scoring.formula":
      "final = 0.40·Relevance + 0.15·Authority + 0.15·Recency + 0.15·Citation + 0.15·Evidence (weights are configurable in Settings)",
    "about.scoring.signalsTitle": "What the signals mean",
    "about.architecture.title": "Architecture",
    "about.architecture.caption":
      "A React frontend, a FastAPI + LangGraph backend, and a single-file SQLite database (relational + sqlite-vec + FTS5).",
    "about.features.title": "Features",
    "about.feat.depth.title": "Depth presets",
    "about.feat.depth.desc":
      "One-click depth selection from Quick to Exhaustive.",
    "about.feat.hitl.title": "HITL plan approval",
    "about.feat.hitl.desc":
      "Edit and approve sub-questions before research starts.",
    "about.feat.gap.title": "Iterative gap loop",
    "about.feat.gap.desc":
      "Missing angles trigger a new research round automatically.",
    "about.feat.snowball.title": "Citation snowballing",
    "about.feat.snowball.desc":
      "Discovers new sources via the citation graph of strong ones.",
    "about.feat.bilingual.title": "Bilingual search",
    "about.feat.bilingual.desc":
      "Queries are expanded TR↔EN for broader coverage.",
    "about.feat.transparent.title": "Transparent scoring",
    "about.feat.transparent.desc":
      "Each source's score, 'why kept' rationale, and whether the report cites it are visible; inline [n] markers jump to the exact source.",
    "about.feat.verify.title": "Citation verification",
    "about.feat.verify.desc":
      "Every [n] citation is checked against the source's actual text (embedding + LLM): supported / partial / unsupported / unverifiable. Unsupported claims are routed back for re-research, and the certainty score is the share of claims their sources actually back.",
    "about.feat.quality.title": "Quality scorecard",
    "about.feat.quality.desc":
      "A reference-free self-assessment — groundedness, citation precision/coverage, answer relevance and source diversity plus an overall score — shown at a glance beside the report.",
    "about.feat.crag.title": "Adaptive depth (CRAG)",
    "about.feat.crag.desc":
      "Each sub-question is graded sufficient / ambiguous / weak by reranker confidence (not raw source COUNT). Weak ones get a targeted extra round; when coverage is already strong the loop exits early instead of burning the round budget.",
    "about.feat.context.title": "Contextual retrieval",
    "about.feat.context.desc":
      "Each chunk is enriched with a one-sentence source context before embedding + full-text indexing, so a chunk that lost its document context still matches. The raw chunk is kept separately for display.",
    "about.feat.selfimprove.title": "Self-improving",
    "about.feat.selfimprove.desc":
      "Self-refine (critique-then-revise the draft), reflexion (a 'why unsupported' note that steers a targeted retry), and escalation of contested claims to a stronger model.",
    "about.feat.cost.title": "Cost & token transparency",
    "about.feat.cost.desc":
      "Per-run tokens and cost are tracked and shown in the agent trace (free on local Ollama; an estimated $ with a cloud key).",
    "about.feat.disagreement.title": "Disagreement detection",
    "about.feat.disagreement.desc":
      "The report explicitly surfaces where sources conflict or remain uncertain, in a dedicated section.",
    "about.feat.diversity.title": "Source diversity",
    "about.feat.diversity.desc":
      "Domain diversity is measured; an echo-chamber warning fires when evidence concentrates in one domain.",
    "about.feat.trail.title": "Research trail",
    "about.feat.trail.desc":
      "Transparently track which queries were issued, how many hits each returned, and which sources were kept or dropped.",
    "about.feat.ask.title": "Ask the report",
    "about.feat.ask.desc":
      "After a report lands, ask follow-up questions answered only from that run's gathered sources — with the same clickable [n] citations.",
    "about.feat.console.title": "Live terminal/console",
    "about.feat.console.desc":
      "Every agent step streams to a real-time live console.",
    "about.feat.hybrid.title": "Hybrid LLM",
    "about.feat.hybrid.desc":
      "Toggle between cloud APIs and a local Ollama model.",
    "about.feat.embedding.title": "Local multilingual embedding",
    "about.feat.embedding.desc": "On-device embedding and reranking with bge-m3.",
    "about.feat.export.title": "Citation & report export",
    "about.feat.export.desc":
      "BibTeX, RIS, Markdown, CSL-JSON and printable HTML.",
    "about.feat.multilang.title": "Multi-language report",
    "about.feat.multilang.desc":
      "Get the report in one or more languages you choose, each generated in parallel.",
    "about.contribute.title": "Contribute",
    "about.contribute.intro":
      "Advanced Web Search is an open-source (MIT) project and we welcome your contributions. To get started:",
    "about.contribute.stack.title": "Tech stack",
    "about.contribute.stack.desc":
      "Frontend: React 19, Vite, Tailwind. Backend: Python, FastAPI, LangGraph, LiteLLM, fastembed (bge-m3). Data: single-file SQLite + sqlite-vec + FTS5.",
    "about.contribute.layout.title": "Project layout",
    "about.contribute.layout.desc":
      "backend/advanced_web_search/{graph/nodes, sources, retrieval, scoring, llm, api} · frontend/src",
    "about.contribute.dev.title": "Dev environment",
    "about.contribute.dev.desc": "Run the dev server: python scripts/dev.py",
    "about.contribute.tests.title": "Tests",
    "about.contribute.tests.desc": "Run the tests: pytest tests/",
    "about.contribute.ideas.title": "Good first contribution ideas",
    "about.contribute.idea1":
      "Add a new source provider by implementing the SourceProvider interface in backend/advanced_web_search/sources/.",
    "about.contribute.idea2":
      "Add a new agent node under graph/nodes, or improve an existing prompt.",
    "about.contribute.idea3":
      "Add a new UI language in i18n.ts, or improve the source scoring.",
    "about.legend.title": "Shape guide",
    "about.diagramFailed": "The diagram could not be drawn: {error}",
  },
});
