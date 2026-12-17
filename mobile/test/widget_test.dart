// Prova di base dell'app: il server interno serve la pagina mobile su una porta fissa (la pagina
// ricorda il PC abbinato nella memoria del browser, che dipende dalla porta).
import 'package:flutter_test/flutter_test.dart';

import 'package:deception_radar/main.dart';

void main() {
  test('the local page server uses a fixed port', () {
    expect(LocalServer.preferredPort, 47340);
  });
}
