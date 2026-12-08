class ChatMessage {
  ChatMessage({
    required this.text,
    required this.fromUser,
    this.isError = false,
  });

  final String text;
  final bool fromUser;
  final bool isError;

  static final _arabic = RegExp(r'[؀-ۿ]');
  static final _letters = RegExp(r'[^\s\d\p{P}\p{S}]', unicode: true);

  /// True when most letters are Arabic script, so the bubble is shown right-to-left.
  bool get isArabic {
    final letters = _letters.allMatches(text).length;
    if (letters == 0) return false;
    return _arabic.allMatches(text).length / letters > 0.5;
  }
}
