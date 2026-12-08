import 'dart:convert';

import 'package:http/http.dart' as http;

/// Talks to the Python API (backend/api.py).
///
/// The default URL works on the Android emulator. On a real phone, run:
///   flutter run --dart-define=API_URL=http://YOUR_PC_IP:8000
class ApiClient {
  ApiClient({String? baseUrl, http.Client? client})
      : baseUrl = baseUrl ??
            const String.fromEnvironment(
              'API_URL',
              defaultValue: 'http://10.0.2.2:8000',
            ),
        _client = client ?? http.Client();

  final String baseUrl;
  final http.Client _client;

  // Local models can be slow on the first answer.
  static const _timeout = Duration(seconds: 120);

  Future<String> sendMessage(String userId, String message) async {
    final data = await _post('/chat', {'user_id': userId, 'message': message});
    return data['reply'] as String;
  }

  Future<void> reset(String userId) async {
    await _post('/reset', {'user_id': userId});
  }

  Future<Map<String, dynamic>> _post(String path, Map<String, dynamic> body) async {
    final response = await _client
        .post(
          Uri.parse('$baseUrl$path'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode(body),
        )
        .timeout(_timeout);
    if (response.statusCode != 200) {
      throw ApiException('Server error ${response.statusCode}');
    }
    // Decode as UTF-8 explicitly, otherwise Arabic text arrives garbled.
    return jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
  }
}

class ApiException implements Exception {
  ApiException(this.message);

  final String message;

  @override
  String toString() => message;
}
