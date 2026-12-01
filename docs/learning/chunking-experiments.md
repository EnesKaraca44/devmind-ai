# Chunking deneyleri (Sprint 3)

> Durum: Sprint 3 kapsamında yazıldı. Parçalar henüz veritabanına kaydedilmiyor; yükleme akışına
> bağlama (parse → temizle → parçala → kaydet) Sprint 4'te yapılacak.

## 1. Chunk nedir, neden gerekir?

**Tanım:** Chunk, bir dokümanın arama için ayrılmış küçük ve tek konulu parçasıdır.

**Neden gerekir?**

1. **Model sınırı:** Dil modelleri bir seferde sınırlı metin okur (*context window*). Bütün dokümanı veremeyiz.
2. **Arama keskinliği:** Bir embedding bütün kitabı tek bir vektöre sıkıştırırsa anlam bulanıklaşır. Küçük, tek konulu parçalar daha net eşleşir.
3. **Kaynak gösterme:** "Cevap 7. sayfadan" diyebilmek için parçanın nereden geldiğini bilmek gerekir.

**Kötü bölmenin bedeli:** Kelime ya da cümle ortadan kesilirse parçanın anlamı bozulur. Bozuk parçanın embedding'i de bozuk olur, ve en iyi model bile yanlış parçayla doğru cevap veremez.

## 2. Karakter mi, token mı?

Modeller harf ya da kelime değil **token** (kelime parçası) sayar. Türkçe metin İngilizceden genelde daha fazla token tüketir. Bu sprintte boyutu **karakter** olarak ölçtük. Bu bilinçli bir basitleştirme: gerçek token sayımı, embedding modelini seçince (Sprint 4) o modelin tokenizer'ıyla yapılacak.

## 3. Tasarım: strateji ve iskelet ayrı

Kod: `backend/app/ingestion/chunkers/`

- **Strateji:** `metin → [(başlangıç, bitiş), ...]`. Sadece "nereden keseyim?" sorusunu cevaplar. Dört yöntemin tek farkı budur.
- **İskelet (`chunk_document`):** Her yöntem için ortak işleri yapar: sayfaları dolaşır, kenar boşluklarını kırpar, boş parçaları eler, parçaları numaralandırır, sayfa numarasını ekler.

**Sayfa sınırı kararı:** Bir parça asla iki sayfaya taşmaz. Kaynak gösterme ("sayfa 7") için gerekli. Bedeli: kısa sayfalar küçük parçalar üretir.

**Değişmez kurallar (her yöntem için testlerle sınanır):**

- Sıra korunur, numaralar ardışıktır.
- Boş ya da kenarı boşluklu parça yoktur.
- Hiçbir parça boyut sınırını aşmaz.
- `sayfa_metni[start:end] == parça_metni`. İleride kaynağı orijinal sayfada vurgulamak için gerekli.
- Örtüşme yokken hiçbir karakter kaybolmaz ya da iki kez sayılmaz.
- Aynı girdi ve aynı ayar her zaman aynı sonucu verir.

## 4. Dört yöntem

| Yöntem | Fikir | Artı | Eksi |
|---|---|---|---|
| Sabit boyutlu (`fixed.py`) | Her N karakterde bir kes | En basit, öngörülebilir | Kelimeyi, satırı, cümleyi ortadan keser |
| Sabit + örtüşme | Ardışık parçalar ortak kısım taşır | Sınırda kesilen kelime komşu parçada bütün kalır | Tekrar oluşur (depolama, embedding maliyeti), aramada aynı bilgi iki kez çıkabilir. Sorunu çözmez, etkisini azaltır |
| Cümle farkındalıklı (`sentence.py`) | Cümle sonlarında kes, cümleleri boyuta kadar topla | Düzyazıda cümleleri bütün tutar | Noktalamasız metinde (slayt, kod) "cümle" yoktur. Kodu cümle sanabilir |
| Özyinelemeli (`recursive.py`) | Paragraf → satır → cümle → kelime → karakter sırasıyla, sığmayanı bir alt seviyede böl | Metnin doğal yapısını kullanır. Kelimeyi ancak son çare olarak böler | Küçük artık parçalar üretebilir. İki satıra yazılmış bir ifadeyi ayırabilir |

**Cümle sınırı kuralları:**

- Noktalama (`. ! ? …`) ardından **boşluk** gelmeli. Bu sayede `stdio.h`, `3.14`, `list.sort()` bölünmez.
- Nokta bir **kısaltmaya** aitse cümle bitmez: `Dr.`, `Öğr.Gör.`, `vb.`, `A. Yılmaz`.
- Sonraki harf **küçükse** cümle bitmez: `O "Tamam." dedi.` Bedeli: küçük harfle başlatılmış özensiz cümleler öncekine eklenir.

## 5. Ölçütler

Kod: `chunkers/stats.py`

- **Kırık kelime:** Hiçbir parçanın içinde *bütün olarak* bulunmayan kelime sayısı.
- **Tekrar oranı:** Parçaların toplam uzunluğu ÷ metin uzunluğu. 1,00 tekrar yok demek.

**Sınırları:** Bunlar *yapısal* ölçütlerdir. Bir ifade iki satıra yazılmışsa (`Pre-processor` / `directives`), her kelime bütün kalsa bile ifade bölünebilir ve ölçüt bunu görmez. Asıl soru "arama doğru parçayı buluyor mu?" sorusudur. Onu Sprint 6'da bir soru-cevap test setiyle ölçeceğiz.

## 6. Deney 1: Ders slaytı PDF'i

**Doküman:** 8 sayfalık bir ders slaytı. Yaklaşık 2.900 karakter, 389 kelime, bol kod örneği, her sayfada tekrar eden üst/alt bilgi.

**Tekrarlamak için komut** (backend klasöründe):

```powershell
.\.venv\Scripts\python.exe -m app.ingestion.chunkers.compare "DOSYA.pdf" --size 100 --size 200 --size 400
```

**Kırık kelime sayısı** (389 kelimede), parantez içinde tekrar oranı:

| Boyut | Sabit | Sabit + örtüşme (~%15) | Cümle | Özyinelemeli |
|---|---|---|---|---|
| 100 | 11 | 0 (1,14) | 11 | **0 (0,99)** |
| 200 | 6 | 0 (1,10) | 3 | **0 (0,99)** |
| 400 | 1 | 0 (1,04) | 0 | **0 (1,00)** |

**Gözlemler:**

- **Sabit yöntem:** `Pre-processor directives` ifadesindeki "directives" kelimesini `direct` / `ives` diye böldü.
- **Örtüşme:** 30 karakterlik örtüşme kırık kelimeleri sıfırladı (bedeli %11 tekrar). 60 karaktere çıkarmak hiçbir şey kazandırmadı, tekrarı %29'a çıkardı. Getiri azalıyor.
- **Cümle yöntemi:** Cümle bulucu, C kodundaki `printf( "Hello, World!" );` satırını cümle sonu sandı. Ünlem, kapanan tırnak ve boşluk bir arada olunca cümle sonu kuralının tüm koşullarını sağlıyordu, satırı ortadan böldü. Düzyazı için tasarlanmış bir araç kodda yanılıyor.
- **Özyinelemeli yöntem:** `int main() { ... }` bloğu tek parçada bütün kaldı. Kalan sorunlar şunlar:
  - Sayfa sonunda tek kelimelik (8 karakterlik) bir artık parça oluştu.
  - İki satıra yazılmış bir etiket iki farklı parçaya düştü.

**Gerçek dosyanın ortaya çıkardığı hata:** Bu PDF AES-256 ile şifreliydi ama parolasız açılıyordu (sadece izinler kısıtlıydı). `pypdf`, bu dosyayı açmak için `cryptography` kütüphanesine ihtiyaç duydu ve olmayınca `PyPdfError` ailesinden **olmayan** bir hata fırlattı. Parser bu hatayı yakalayamadı ve API 500 döndü. Düzeltmeden sonra parser kütüphaneden gelen her hatayı `ParserError`'a çeviriyor. Kendi ürettiğimiz test PDF'leri hiç şifreli olmadığı için testler bu hatayı göremezdi.

## 7. Tekrarlayan üst/alt bilgiyi temizleme

Kod: `backend/app/ingestion/cleaners/boilerplate.py`

**Sorun:** Ders hocasının unvanı ve adı her sayfanın başında, ders adı ve sayfa numarası her sayfada geçiyordu. Bunun üç zararı var:

- Aramada her parça bu satırlarla eşleşir.
- Embedding'ler birbirine benzer.
- Sınırlı boyuttaki parçalarda yer kaplar.

**Kodlamadan önce veriyi ölçtük. İki sezgisel varsayım yanlış çıktı:**

1. **"Alt bilgi sayfanın sonundadır" yanlış.** PDF metni çizim sırasıyla çıktığı için alt bilgi birçok sayfada 9. satırdaydı.
2. **"Sık tekrar eden satır alt bilgidir" yanlış.** Slayt etiketleri 8 sayfanın 5'inde geçiyordu ama gerçek içerikti. Kod satırları bazı sayfalarda birkaç kez geçiyordu.

**Seçilen kurallar:** Bir satır, metinli sayfaların **neredeyse hepsinde (≥ %85)** ve her sayfada **en fazla bir kez** geçiyorsa temizlenir. Konuma bakılmaz. 3 sayfadan kısa dokümanlara dokunulmaz.

**Sayfa numarasıyla üç deneme:**

| Deneme | Sonuç |
|---|---|
| Tüm sayıları yok say | `Örnek 1`, `Örnek 2`... gibi numaralı **içerik** silindi |
| Sayfa numarasına eşit **son** sayıyı yok say | 5. sayfadaki `Sayfa 5 / 5` satırında toplam sayfa sayısı seçildi |
| Sayfa numarasına eşit her sayı için ayrı aday anahtar üret, **veri karar versin** | Çalıştı |

İlk iki kuralı testler çürüttü.

**Konum tercihi:** Satır silinmiyor, aynı uzunlukta **boşlukla** değiştiriliyor. Böylece karakterlerin yeri kaymıyor ve parça konumları orijinal sayfaya göre geçerli kalıyor. Bedeli: alt bilgi sayfanın ortasındaysa parçanın içinde bir boşluk dizisi kalıyor. Embedding'den önce boşlukları sadeleştirmek gerekecek (Sprint 4).

**Sonuç** (özyinelemeli yöntem, boyut 200):

- Üst/alt bilgi içeren parça sayısı **9'dan 0'a** indi.
- Toplam kelime sayısı 389'dan 329'a düştü. Aradaki 60 kelime tekrar eden satırlardı.
- 5 parçada boşluk dizisi kaldı.

**Bilinen sınırlar:**

- n. sayfadaki `Örnek n` gibi, sayfa numarasıyla aynı sayıyı taşıyan içerik siliniyor. Bir testle belgelendi.
- Basılı sayfa numarası PDF'teki sıradan farklıysa alt bilgi yakalanmıyor.

## 8. Testlerin yakaladığı hatalar

Bu sprintte testlerin birçoğu ilk çalıştırmada düştü. Hepsinde sebebin kodda mı yoksa test beklentisinde mi olduğunu ayrı ayrı inceledik.

| Nerede | Sebep | Neyi düzelttik? |
|---|---|---|
| Cümle yöntemi | `O "Tamam." dedi.` cümlesi ortadan bölünüyordu | Kod ("sonraki harf küçükse cümle bitmez" kuralı) |
| Ölçütler | Beklentiyi yanlış hesaplamıştım | Test |
| Özyinelemeli yöntem | Parçanın sonundaki ayırıcı boyuta sayılıyordu | Kod (boyut artık kırpılmış uzunlukla ölçülüyor) |
| Özyinelemeli yöntem | Ayırıcının soldaki parçada kaldığını unutmuştum | Test |
| Temizleyici | Numaralı içerik siliniyordu, ve `Sayfa 5 / 5` kaçırılıyordu | Kod (aday anahtarlar) |
| Temizleyici | Test verisinde sayfa numarasıyla çakışan sayılar vardı | Test |

## 9. Öğrenilen dersler

1. **Tek ölçüt yanıltır.** Kırık kelime 0 olsa bile ifadeler bölünebilir. Gerçek kalite ölçümü retrieval değerlendirmesiyle olur (Sprint 6).
2. **Örtüşme bir yamadır.** Doğru yerden kesmek, kötü kesimi tekrarla örtmekten iyidir.
3. **Yöntem dokümanın türüne bağlıdır.** Cümle yöntemi saf düzyazı içindir. Slaytlarda, kodda ve madde listelerinde satır yapısı daha anlamlıdır. Gerçek dokümanların çoğu bu yapıların karışımı olduğu için özyinelemeli yöntem iki deneyde de en sağlam sonucu verdi.
4. **Önce veriye bak, sonra kural yaz.** İki sezgisel varsayım ölçümle çürüdü.
5. **Gerçek dosyalar, test yazarının hayal edemediği durumları getirir.** Şifreli PDF hatasını sadece gerçek bir dosya ortaya çıkardı.
6. **Tek dokümana göre seçilen kural aşırı uyum (overfitting) riski taşır.** Kurallar farklı türde dokümanlarla da sınanmalı. Bkz. Deney 2.

## 10. Açık işler

- Gerçek token sayımı (Sprint 4, embedding modeliyle birlikte).
- Embedding'den önce boşlukları sadeleştirmek (Sprint 4).
- Küçük artık parçalar için "en az boyut" kuralı.
- Parse → temizle → parçala → kaydet akışı (Sprint 4).
- Yöntemlerin retrieval kalitesine etkisini ölçmek (Sprint 6).

## 11. Deney 2: Farklı türde bir doküman

**Amaç:** Deney 1'deki kuralların (özellikle temizleyicinin) tek bir dokümana aşırı uyum sağlayıp sağlamadığını sınamak.

**Doküman:** Bir web sayfasından PDF'e çevrilmiş (headless Chrome), 12 sayfalık Türkçe bir planlama dokümanı. Yaklaşık 22.500 karakter, 3.392 kelime. Başlıklar, madde listeleri, tablolar ve düzyazı karışık. Şifresiz, teknik çıkarım kalitesi temiz: bozuk karakter, ligatür ya da tire bölünmesi yok.

**Kırık kelime sayısı** (3.392 kelimede), parantez içinde tekrar oranı:

| Boyut | Sabit | Sabit + örtüşme (~%15) | Cümle | Özyinelemeli |
|---|---|---|---|---|
| 200 | 70 | 0 (1,15) | 29 | **0 (0,99)** |
| 500 | 23 | 0 (1,14) | 7 | **0 (1,00)** |
| 1000 | 8 | 0 (1,11) | 3 | **0 (1,00)** |

**Gözlemler:**

- **Özyinelemeli yöntem iki dokümanda da her boyutta 0 kırık kelime verdi, hem de tekrarsız.** Sonuç dokümanın türüne bağlı kalmadı.
- **Cümle yöntemi "düzyazı" bir dokümanda da kelime kırdı.** Cümle bulucunun bulduğu en uzun "cümle" 3.204 karakterdi ve 57 satırının 56'sı noktalamasız bitiyordu: madde listeleri ve tablolar. Web kaynaklı dokümanlarda noktalamasız yapılar yaygın. Böyle yapılarda cümle yöntemi sabit kesime düşüyor.
- **Temizleyici hiçbir satır kaldırmadı, ve bu doğru sonuç.** Dokümanda üst/alt bilgi yok. Sayfaların ilk satırları farklı bölüm başlıkları, en çok tekrar eden satır 12 sayfanın sadece 4'ünde geçiyor (%85 eşiğinin çok altında). Kurallar bu dokümanda gerçek içeriği yanlışlıkla silmedi (yanlış pozitif yok).

**Yeni bir sorun: simge (ikon) karakterleri.** 12 sayfanın 11'inde toplam 119 tane Unicode **Özel Kullanım Alanı** (U+E000–U+F8FF) karakteri çıktı. Bunlar web sayfalarındaki simge yazı tiplerinden geliyor: ekranda bir simge görünüyor, metin olarak anlamsız. Deney 1'deki kalite kontrolü bunları aramıyordu. Bunun için ayrı bir temizlik adımı yazıldı (Bölüm 12).

**Bu deneyin cevapladığı soru:** Temizleyici iki farklı dokümanda doğru davrandı. Birinde iki satır türünü buldu, diğerinde haklı olarak hiçbir şey bulmadı. Bu güven verici, ama iki doküman hâlâ küçük bir örnek. Kuralların asıl sınavı Sprint 6'daki değerlendirme setiyle olacak.

## 12. Simge (ikon) karakterlerini temizleme

Kod: `backend/app/ingestion/cleaners/icons.py`, zincir: `cleaners/pipeline.py`

**Neden?** Özel Kullanım Alanı karakterlerinin evrensel bir anlamı yok: aynı kod bir yazı tipinde ok, başka bir yazı tipinde yıldız olabilir. Metinde kalırlarsa embedding'i kirletir ve token bütçesini boşa harcarlar.

**Nasıl?** Her simge karakteri tek bir boşlukla değiştirilir. Uzunluk değişmediği için parça konumları orijinal sayfayla hizalı kalır. Emoji, `€`, `©`, `→`, `★` gibi standart semboller bu bölgede değildir, onlara dokunulmaz.

**Güvenlik kuralı:** Bazı bozuk PDF'ler normal harfleri de bu bölgeye yerleştirir (hatalı yazı tipi eşlemesi). Simge oranı %5'in üzerindeyse **ve** en az 20 simge karakteri varsa, metne dokunulmaz, sadece uyarı verilir. Böyle bir durumda karakterleri sessizce silmek, kullanıcının gerçek metnini fark ettirmeden yok etmek olurdu.

İlk sürümde yalnızca oran şartı vardı. Testler gösterdi ki 1–2 ikonlu kısa bir notta bile oran kolayca %5'i aşıyor. Adet şartı bu yüzden eklendi.

**Zincir sırası:** Önce simgeler, sonra üst/alt bilgi. Bir başlık satırındaki ikon, satırın sayfalar arasında eşleşmesini zorlaştırabilirdi.

**Sonuç:**

- Deney 2'deki dokümanda 119 simge karakterinin hepsi temizlendi, sayfa uzunlukları birebir korundu.
- Deney 1'deki dokümanda simge karakteri yoktu, zincir sadece üst/alt bilgiyi temizledi.

Tekrarlamak için:

```powershell
.\.venv\Scripts\python.exe -m app.ingestion.chunkers.compare "DOSYA.pdf" --size 500 --clean
```
