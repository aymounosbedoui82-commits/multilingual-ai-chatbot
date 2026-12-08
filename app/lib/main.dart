import 'package:flutter/material.dart';

import 'api_client.dart';
import 'chat_screen.dart';

void main() => runApp(const SmartDeskApp());

class SmartDeskApp extends StatelessWidget {
  const SmartDeskApp({super.key, this.api});

  /// Injected in tests; the real app creates its own client.
  final ApiClient? api;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'SmartDesk',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorSchemeSeed: const Color(0xFF0F766E),
        useMaterial3: true,
      ),
      home: ChatScreen(api: api ?? ApiClient()),
    );
  }
}
