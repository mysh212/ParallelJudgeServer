'use strict'
// Node 17+ (OpenSSL 3) removed MD4, which uglifyjs-webpack-plugin still uses
// to hash cache entries. Fall back to SHA-256 only when MD4 is unavailable.
const crypto = require('crypto')
const createHash = crypto.createHash

try {
  createHash('md4')
} catch (e) {
  crypto.createHash = function (algorithm, options) {
    if (typeof algorithm === 'string' && algorithm.toLowerCase() === 'md4') {
      return createHash.call(this, 'sha256', options)
    }
    return createHash.call(this, algorithm, options)
  }
}
