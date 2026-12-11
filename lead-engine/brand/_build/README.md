# Logo build

`make_logos.py` রেখেছি logo concept-গুলো আবার বানানোর জন্য। Wordmark-এর অক্ষরগুলো Sora font থেকে path-এ রূপান্তর করা, তাই চালাতে Sora font লাগবে।

- Font: Sora variable font, https://github.com/google/fonts/tree/main/ofl/sora (SIL Open Font License 1.1, দেখুন `Sora-OFL.txt`)
- চালানো: `python -P make_logos.py <Sora[wght].ttf> ../concepts`
- লাগবে: `fontTools`
