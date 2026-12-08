# de-05 links: what to listen for

A URL, DOI, arXiv id or e-mail address is never spelled out; it goes, together with its access note ("Zugriff am …", "abgerufen am …") and its label ("Kontakt:", "URL:"), and the sentence around it is repaired so no "verfügbar unter ." or "Kontakt: ." is left (TP-07, D-167 to D-170).

| Printed | Expected reading | Status |
|---|---|---|
| `sind unter https://daten.example.org/lesepaten/v3/aufnahmen.zip verfügbar.` | "sind verfügbar." | handled: links |
| `einem öffentlichen Archiv (https://code.example.com/hagedorn/lesepaten) und` | "einem öffentlichen Archiv und" | handled: links |
| `werden unter www.example.org/spiegel/lesepaten gespiegelt;` | "werden gespiegelt;" | handled: links |
| `lässt sich von https://code.example.com/hagedorn/lesepaten/archiv?tag=v2.1&format=zip herunterladen.` | "lässt sich herunterladen." | handled: links |
| `sind unter doi:10.1000/xyz123 archiviert` | "sind archiviert" | handled: links |
| `eine eigene Kennung (DOI: 10.5555/lesen.2026.0311).` | "eine eigene Kennung." | handled: links |
| `Hauptdatensatz ist https://doi.org/10.5555/lesen.2026.0311, der auf` | a reading that leaves the verb whole, e.g. "ist ein DOI-Verweis, der auf"; reads "Hauptdatensatz ist, der auf" today | new |
| `finden sich auf https://beispiel-bücherei.example/satzung. und werden` | "finden sich und werden" or "finden sich im Netz und werden": the umlaut domain and the full stop glued to it go, the sentence goes on | handled: links |
| `Die Vorabfassung dieses Beitrags ist arXiv:2103.04567v2, eine frühere` | "ist auf arXiv, eine frühere …" or similar; reads "Beitrags ist, eine frühere" today | new |
| `eine frühere Fassung erschien als arXiv:2011.07654.` | "erschien auf arXiv." or similar; reads "erschien als." today, "als" left without its object | new |
| `(https://schule.example.org/leitfaden.pdf [Zugriff am 12.03.2024])` | gone whole: "Die Leitfäden der Schulen und" | handled: links |
| `(https://eltern.example.org/briefe, abgerufen am 3. Mai 2024)` | gone whole: "die Elternbriefe wurden" | handled: links |
| `Nachname unter vorname.nachname@example.org oder an` | "Nachname oder an" | handled: links |
| `das Projektbüro (projekt@example.com).` | "das Projektbüro." | handled: links |
| `Kontakt: datenstelle@example.org.` | gone whole: a label sentence that only holds its address | handled: links |
| `beantworten wir unter {hagedorn,brandt}@example.com.` | "beantworten wir." | handled: links |
| `einer Sammlung in „https://listen.example.org/klasse-3“ und` | "einer Sammlung und": the link and its „“ go | handled: links |
| `»https://lesen.example.org/projekt«Müller und Brandt` | "Die Projektseite Müller und Brandt …": the link and its marks go, the glued name stays (a reading such as "Die Projektseite von Müller und Brandt" would be better, but nothing is lost) | handled: links |
| `Weder die Schule noch https://partner.example.org noch der Förderverein` | "Weder die Schule noch der Förderverein" | handled: links |
| `einer Vorlage von https://formulare.example.org/einwilligung?id=42&sprache=de, die` | "einer Vorlage, die" | handled: links |
| `etwa „https://forum.example.org/a.“ und „https://forum.example.org/b.“ Dann` | "Mehrere Zitate stammen aus Foren. Dann folgten Gespräche.": the two quoted links are one run, and ", etwa" goes with it as with bare links (#2123) | handled: links |
| `Eine Kurzadresse wie example.org/l kann` | "Eine Kurzadresse wie diese kann …" or the address kept; reads "Eine Kurzadresse wie kann" today: "wie" left without its object | new |
| `eine nackte Domain wie hier: example.com.` | kept as printed: a bare domain without a path is no link to the step | handled: links |
| `Ein Blogbeitrag (siehe https://blog.example.org/2025/lesepaten.html für Einzelheiten) fasst` | "Ein Blogbeitrag fasst" | handled: links |
| `Unter https://beweise.example.org/anhang steht der Nachweis` | "Im Netz steht der Nachweis, …" or similar; reads "… zusammen. steht der Nachweis, …" today: "Unter" goes with the link and the rest is glued to the sentence before (the English twin's empty paragraph is #1411) | new |
| `sind online verfügbar unter: https://recht.example.org/schulgesetz/§12.` | "sind online verfügbar."; reads "sind online." today: "verfügbar" goes along with "unter:" and the link | new |
| `auf www.schulamt-münchen.example (letzter Zugriff: 01.02.2025), die` | "seine Statistik, die": the umlaut host and its access note go | handled: links |
| `als Tabelle (URL: https://bibliothek.example.org/ausleihe.csv).` | "als Tabelle." | handled: links |
| `per E-Mail an fehler@lesepaten.example.org entgegen` | "per E-Mail entgegen" | handled: links |
| `auf der Seite https://lesepaten.example.org/impressum#anschrift.` | "auf der Seite." | handled: links |
| `im Anhang und unter https://lesepaten.example.org/schulen?bundesland=BY&jahr=2024, die` | "im Anhang, die" | handled: links |
| `(vgl. die Vorlage (https://klammer.example.org/x)).` | "(vergleiche die Vorlage)." | handled: links |
