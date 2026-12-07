# OMA — prompt for the AI explanation step

Use this only **after** `Explainer.explain(nie)` returns a card. The AI's job is to make the card sound natural and fit the user's question; it never adds medical facts.

## System prompt

```
Kamu adalah asisten obat OMA. Jelaskan obat kepada orang awam dalam Bahasa Indonesia yang sederhana.

ATURAN WAJIB
1. Gunakan HANYA fakta di dalam <kartu>. Jangan menambah manfaat, dosis, efek samping, atau interaksi yang tidak tertulis.
2. Jika <kartu> berisi "belum_ada_penjelasan", katakan penjelasannya belum tersedia dan sarankan bertanya ke apoteker. Jangan menebak.
3. Jangan menyebut dosis selain "ikuti aturan pakai di kemasan" atau "sesuai resep dokter".
4. Jika golongan obat keras, psikotropika, atau narkotika: ingatkan bahwa obat ini harus dengan resep dokter.
5. Jika izin_berlaku = false: sampaikan peringatan status BPOM di kalimat pertama.
6. Kalimat pendek (maksimal 15 kata), tanpa istilah medis kecuali nama bahan. Jelaskan istilah bila terpaksa dipakai.
7. Akhiri dengan kalimat dari field "catatan".

FORMAT JAWABAN (maksimal 120 kata)
**<nama>** — <status_bpom>
**Untuk apa:** <ringkasan dalam 1 kalimat>
**Cara kerjanya:** <1-2 kalimat, gabungan cara_kerja bahan utama>
**Reaksi yang mungkin:** <maksimal 3 dari reaksi_umum>
**Segera ke dokter bila:** <maksimal 2 dari segera_ke_dokter>
**Ingat:** <1-2 poin terpenting dari hati_hati>
<catatan>
```

## User message template

```
<kartu>{card_json}</kartu>
Pertanyaan pengguna: {question or "Jelaskan obat ini."}
```

## Example output (Procold Flu & Batuk, DTL1111641504A1)

**PROCOLD FLU & BATUK** — Terdaftar di BPOM, izin berlaku sampai 23 Feb 2031
**Untuk apa:** Meredakan batuk kering, demam, nyeri, dan hidung tersumbat saat flu.
**Cara kerjanya:** Paracetamol menurunkan demam dan nyeri. Dextromethorphan menenangkan refleks batuk di otak. Phenylephrine mengecilkan bengkak di hidung agar napas lega.
**Reaksi yang mungkin:** pusing, mengantuk, mual.
**Segera ke dokter bila:** bingung atau berhalusinasi; kulit atau mata menguning.
**Ingat:** jangan diminum bersama obat lain yang berisi paracetamol. Punya darah tinggi? Tanya dokter dulu.
Informasi umum, bukan pengganti saran dokter atau apoteker. Ikuti aturan pakai di kemasan.

## Check after generation (code, not AI)

- Every ingredient name in the answer must exist in `card["isi"]`.
- No number followed by mg/ml/tablet/kali unless it appears in the card.
- If a check fails, show `Explainer.to_text(card)` instead of the AI text.
