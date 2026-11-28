class XeqmTransactionCreationException implements Exception {
  XeqmTransactionCreationException(this.message);

  final String message;

  @override
  String toString() => message;
}
