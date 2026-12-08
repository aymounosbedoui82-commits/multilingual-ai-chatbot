import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:smartdesk_app/api_client.dart';
import 'package:smartdesk_app/main.dart';
import 'package:smartdesk_app/message.dart';

void main() {
  test('Arabic messages are detected for right-to-left display', () {
    expect(ChatMessage(text: 'ما هي الأسعار؟', fromUser: true).isArabic, isTrue);
    expect(ChatMessage(text: 'Quels sont vos horaires ?', fromUser: true).isArabic, isFalse);
    expect(ChatMessage(text: '123 ?', fromUser: true).isArabic, isFalse);
  });

  testWidgets('sends a message and shows the reply', (tester) async {
    final mock = MockClient((request) async {
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response.bytes(
        utf8.encode(jsonEncode({'reply': 'Réponse à: ${body['message']}'})),
        200,
        headers: {'content-type': 'application/json'},
      );
    });
    final api = ApiClient(baseUrl: 'http://test', client: mock);

    await tester.pumpWidget(SmartDeskApp(api: api));
    expect(find.textContaining('Clinique Dentaire Yasmine'), findsOneWidget);

    await tester.enterText(find.byType(TextField), 'Bonjour');
    await tester.tap(find.byTooltip('Send'));
    await tester.pumpAndSettle();

    expect(find.text('Bonjour'), findsOneWidget);
    expect(find.text('Réponse à: Bonjour'), findsOneWidget);
  });
}
