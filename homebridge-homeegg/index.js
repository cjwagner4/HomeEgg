'use strict';

const { HomeEggPlatform, PLATFORM_NAME } = require('./lib/platform');

module.exports = (api) => {
  api.registerPlatform(PLATFORM_NAME, HomeEggPlatform);
};
