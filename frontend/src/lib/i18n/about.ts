import { messages } from "./messages";

// The About page.
export const about = messages({
  tr: {
    "about.title": "Nasıl çalışır",
    "about.intro":
      "Bir soru sorduğunuzda uygulama onu alt sorulara böler, akademik dizinlerde ve web'de arar, bulduklarını puanlar ve yalnızca bu kaynaklara dayanan bir rapor yazar. Sonra atıflı iddiaları kaynakların metniyle karşılaştırır. Atıfsız cümleler denetlenmez.",
    "about.steps": "Adımlar",
    "about.diagram":
      "Adımların sırası: planlama, kaynak arama, puanlama, eksik kontrolü, rapor yazımı, atıf kontrolü. Eksik kalırsa aramaya, atıflar tutmazsa yazıma dönülür.",
    "about.diagram.more": "eksik var",
    "about.diagram.rewrite": "atıflar tutmuyor",
    "about.diagram.done": "Rapor",
    "about.step.plan":
      "Dil modeli soruyu alt sorulara ayırır ve atlanmış bakış açılarını ekler. Plan onayı açıksa burada sizi bekler.",
    "about.step.search":
      "OpenAlex, Crossref, arXiv, PubMed, Europe PMC, Semantic Scholar gibi dizinlerde ve web'de aranır; açık erişimli tam metinler okunur.",
    "about.step.rank":
      "Her kaynak beş ölçütle 0–100 arasında puanlanır: ilgi, otorite, güncellik, atıf etkisi ve kanıt türü. Eşiğin altındakiler elenir.",
    "about.step.gap":
      "Cevapsız kalan yön varsa yeni aramalarla bir tur daha yapılır. Tur sayısını arama derinliği belirler.",
    "about.step.write":
      "Rapor yalnızca tutulan kaynaklardan yazılır; her iddianın yanında [1] gibi bir atıf bulunur.",
    "about.step.verify":
      "Bağlantıların çalışıp çalışmadığına ve kaynağın iddiayı gerçekten söyleyip söylemediğine bakılır. Çok sayıda atıf tutmazsa rapor yeniden yazılır.",
    "about.read": "Raporu nasıl okumalı",
    "about.read.verdicts": "Atıf işaretlerinin renkleri kontrolün sonucudur:",
    "about.verdict.supported": "Kaynak iddiayı açıkça söylüyor.",
    "about.verdict.partial": "Kaynak iddianın bir bölümünü söylüyor.",
    "about.verdict.unsupported":
      "Kaynağın metninde bu iddia yok. Bu cümleye güvenmeden kaynağı okuyun.",
    "about.verdict.unverifiable": "Kaynağın karşılaştırılacak metni alınamadı.",
    "about.read.score":
      "Kaynak puanı, kaynağın bu soru için ne kadar uygun olduğunu gösterir; içeriğinin doğru olduğunu değil. Ağırlıklarını Ayarlar'dan değiştirebilirsiniz.",
    "about.read.limits":
      "Kontrolü de bir dil modeli yapar ve yanılabilir. Ücretli makalelerin çoğunda yalnızca özet okunur. Önemli bir karar için kaynağın kendisine bakın.",
    "about.data": "Verileriniz nerede",
    "about.data.local":
      "Projeler, kaynaklar ve ayarlar bu bilgisayardaki tek bir veritabanı dosyasında durur; hesap açılmaz, kullanım verisi toplanmaz.",
    "about.data.out":
      "Dışarı giden şeyler: arama sorguları kaynak sağlayıcılara, sorunuz ve kaynak metinleri seçtiğiniz dil modeline. Yerel bir model seçerseniz bu ikinci kısım da bilgisayarınızda kalır.",
    "about.settings": "Modeli ve kaynakları ayarla",
    "about.source": "Kaynak kodu",
  },
  en: {
    "about.title": "How it works",
    "about.intro":
      "When you ask a question, the app breaks it into sub-questions, searches academic indexes and the web, scores what it finds and writes a report from those sources only. Then it compares the cited claims with the text of their sources. Sentences without a citation are not checked.",
    "about.steps": "The steps",
    "about.diagram":
      "Order of the steps: planning, finding sources, scoring, gap check, writing the report, citation check. It goes back to searching if something is missing, and back to writing if the citations do not hold.",
    "about.diagram.more": "something missing",
    "about.diagram.rewrite": "citations do not hold",
    "about.diagram.done": "Report",
    "about.step.plan":
      "The language model splits the question into sub-questions and adds angles that were missed. With plan approval on, it waits for you here.",
    "about.step.search":
      "Indexes such as OpenAlex, Crossref, arXiv, PubMed, Europe PMC and Semantic Scholar are searched, and the web; open-access full texts are read.",
    "about.step.rank":
      "Each source gets a score from 0 to 100 from five signals: relevance, authority, recency, citations and type of evidence. Those below the threshold are dropped.",
    "about.step.gap":
      "If part of the question is still open, another round of searches follows. The search depth sets how many rounds there can be.",
    "about.step.write":
      "The report is written from the kept sources only, with a citation such as [1] next to each claim.",
    "about.step.verify":
      "Links are checked, and so is whether the source really says what the report claims. If too many citations fail, the report is written again.",
    "about.read": "How to read a report",
    "about.read.verdicts": "The colour of a citation is the result of its check:",
    "about.verdict.supported": "The source clearly says so.",
    "about.verdict.partial": "The source says part of it.",
    "about.verdict.unsupported":
      "The text of the source does not say this. Read the source before you rely on the sentence.",
    "about.verdict.unverifiable":
      "There was no text of the source to compare with.",
    "about.read.score":
      "The score of a source says how well it suits this question, not whether its content is right. You can change the weights in Settings.",
    "about.read.limits":
      "The check is done by a language model too and can be wrong. Of most paywalled articles only the abstract is read. For an important decision, go to the source itself.",
    "about.data": "Where your data is",
    "about.data.local":
      "Projects, sources and settings are in one database file on this computer. There is no account and no usage tracking.",
    "about.data.out":
      "What leaves it: search queries go to the source providers, your question and the source texts to the language model you chose. With a local model, that second part stays on your computer too.",
    "about.settings": "Set up models and sources",
    "about.source": "Source code",
  },
});
