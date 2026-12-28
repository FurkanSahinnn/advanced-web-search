import { messages } from "./messages";

// Settings frame, roles, research defaults, sources and usage.
export const settings = messages({
  tr: {
    "settings.title": "Ayarlar",
    "settings.role.planner": "Planlayıcı",
    "settings.role.moderator": "Moderatör",
    "settings.role.synthesizer": "Sentezleyici",
    "settings.role.verifier": "Doğrulayıcı",
    "settings.role.repo_planner": "Depo Planlayıcı",
    "settings.role.repo_explainer": "Depo Açıklayıcı",
    "settings.weights": "Puanlama Ağırlıkları",
    "settings.weightsHint": "Toplam otomatik olarak 1'e normalize edilir.",
    "settings.requireApproval": "Plan onayı iste",
    "settings.requireApproval.desc":
      "Araştırma başlamadan önce durur, alt-soruları onayınıza ve düzenlemenize sunar.",
    "settings.keepThreshold": "Tutma eşiği",
    "settings.keepThreshold.desc":
      "Bir kaynağın tutulması için gereken minimum final skor; altındakiler elenir (0–1).",
    "settings.fits": "Uygun",
    "settings.tooBig": "Yetersiz RAM",
    "settings.save": "Kaydet",
    "settings.saving": "Kaydediliyor…",
    "settings.saved": "Kaydedildi",
    "settings.stored": "Kayıtlı",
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
    "settings.section.mcp": "MCP",

    "weights.relevance": "İlgi",
    "weights.authority": "Otorite",
    "weights.recency": "Güncellik",
    "weights.citation_impact": "Atıf etkisi",
    "weights.evidence": "Kanıt",
    "weights.relevance.desc":
      "Kaynağın soruyla ne kadar örtüştüğü (cross-encoder reranker skoru). En belirleyici sinyal.",
    "weights.authority.desc":
      "Kaynağın güvenilirliği — yayın yeri / alan adı itibarı, hakemli olup olmadığı.",
    "weights.recency.desc":
      "Kaynağın ne kadar güncel olduğu (zaman-azalımı); yeni çalışmalar daha yüksek puan alır.",
    "weights.citation_impact.desc":
      "Akademik etki — kaç kez atıf aldığı (logaritmik ölçek).",
    "weights.evidence.desc":
      "Kanıt türünün gücü (ör. RCT > hakemli > preprint) ve açık erişim tam-metin.",

    "roles.intro":
      "Bir araştırma, farklı işler yapan rollere bölünür. Hepsi aynı modeli kullanabilir ya da işe göre ayrılabilir.",
    "roles.default": "Varsayılan model",
    "roles.defaultHint": "Kendine ait bir modeli olmayan her rol bunu kullanır.",
    "roles.presets": "Hazır dağılımlar",
    "roles.presetsHint":
      "Seçtiğiniz programın modellerini işlerin ağırlığına göre dağıtır. OpenCode'da modelleri kendiniz seçersiniz.",
    "roles.presetCli": "Dağılımın programı",
    "roles.preset.same": "Hepsi aynı",
    "roles.preset.sameHint": "Her rol varsayılan modeli kullanır.",
    "roles.preset.balanced": "Dengeli",
    "roles.preset.balancedHint":
      "Planlama hafif, doğrulama orta, rapor yazımı güçlü modelde.",
    "roles.preset.best": "En iyi",
    "roles.preset.bestHint":
      "Yazım ve doğrulama en güçlü, planlama orta modelde. Limitinizi en hızlı bu harcar.",
    "roles.preset.economical": "Ekonomik",
    "roles.preset.economicalHint":
      "Rapor yazımı orta, diğer işler hafif modelde. Limitiniz en uzun böyle dayanır.",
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

    "sources.intro":
      "Araştırmalarda taranan kaynaklar. Anahtar isteyenler .env dosyasından açılır.",
    "sources.academic": "Akademik",
    "sources.web": "Web",
    "sources.on": "Açık",
    "sources.off": "Kapalı",
    "sources.needsKey": "Anahtar gerekli",
    "sources.reranker": "Sıralama modelinin lisansı",
    "sources.rerankerText":
      "Kaynakları sıralayan varsayılan model (jina-reranker-v2-base-multilingual) CC-BY-NC-4.0 lisanslıdır, yani yalnızca ticari olmayan kullanım içindir. Ticari kullanım için Jina AI'dan lisans alın veya AWSEARCH_RERANK_MODEL ile başka bir model seçin.",

    "usage.intro":
      "Bu bilgisayardaki programların bildirdiği plan limitleri. Bu uygulama dışındaki kullanımınız da dahildir.",
    "usage.checked": "{ago} kontrol edildi",
    "usage.inPlan": "planınıza dahil",
  },
  en: {
    "settings.title": "Settings",
    "settings.role.planner": "Planner",
    "settings.role.moderator": "Moderator",
    "settings.role.synthesizer": "Synthesizer",
    "settings.role.verifier": "Verifier",
    "settings.role.repo_planner": "Repo Planner",
    "settings.role.repo_explainer": "Repo Explainer",
    "settings.weights": "Scoring Weights",
    "settings.weightsHint": "The total is automatically normalized to 1.",
    "settings.requireApproval": "Require plan approval",
    "settings.requireApproval.desc":
      "Pauses before research so you can review and edit the plan (sub-questions) first.",
    "settings.keepThreshold": "Keep threshold",
    "settings.keepThreshold.desc":
      "Minimum final score a source needs to be kept; anything lower is dropped (0–1).",
    "settings.fits": "Fits",
    "settings.tooBig": "Not enough RAM",
    "settings.save": "Save",
    "settings.saving": "Saving…",
    "settings.saved": "Saved",
    "settings.stored": "Stored",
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
    "settings.section.mcp": "MCP",

    "weights.relevance": "Relevance",
    "weights.authority": "Authority",
    "weights.recency": "Recency",
    "weights.citation_impact": "Citation impact",
    "weights.evidence": "Evidence",
    "weights.relevance.desc":
      "How closely the source matches your question (cross-encoder reranker score). The dominant signal.",
    "weights.authority.desc":
      "Source credibility — venue / domain reputation and whether it's peer-reviewed.",
    "weights.recency.desc":
      "How recent the source is (time-decay); newer work scores higher.",
    "weights.citation_impact.desc":
      "Academic impact — how often it has been cited (logarithmic scale).",
    "weights.evidence.desc":
      "Strength of the evidence type (e.g. RCT > peer-reviewed > preprint) and open-access full text.",

    "roles.intro":
      "Research is split into roles that do different jobs. They can all use one model, or each the one that suits its job.",
    "roles.default": "Default model",
    "roles.defaultHint": "Used by every role without a model of its own.",
    "roles.presets": "Presets",
    "roles.presetsHint":
      "Spreads the models of the chosen program by how demanding each job is. With OpenCode you choose the models yourself.",
    "roles.presetCli": "Program for the preset",
    "roles.preset.same": "Same for all",
    "roles.preset.sameHint": "Every role uses the default model.",
    "roles.preset.balanced": "Balanced",
    "roles.preset.balancedHint":
      "Planning on a light model, checking on a middle one, the report on a strong one.",
    "roles.preset.best": "Best",
    "roles.preset.bestHint":
      "Writing and checking on the strongest model, planning on a middle one. Uses up your limits fastest.",
    "roles.preset.economical": "Economical",
    "roles.preset.economicalHint":
      "The report on a middle model, everything else on a light one. Makes your limits last longest.",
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

    "sources.intro":
      "Where research looks. Sources that need a key are turned on in the .env file.",
    "sources.academic": "Academic",
    "sources.web": "Web",
    "sources.on": "On",
    "sources.off": "Off",
    "sources.needsKey": "Needs a key",
    "sources.reranker": "Licence of the ranking model",
    "sources.rerankerText":
      "The default model that ranks sources (jina-reranker-v2-base-multilingual) is licensed under CC-BY-NC-4.0, which means non-commercial use only. For commercial use, get a licence from Jina AI or set another model with AWSEARCH_RERANK_MODEL.",

    "usage.intro":
      "Plan limits reported by the programs on this computer. They include what you use outside this app.",
    "usage.checked": "checked {ago}",
    "usage.inPlan": "included in your plan",
  },
});
