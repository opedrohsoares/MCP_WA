'use strict';
// Devolve a mensagem sem o campo `media`: o que o gancho deixa de fora não é gravado.
// O arquivo de uma mensagem continua disponível sob demanda (POST .../media), que é
// como o transcritor busca só o que vai transcrever.
function semMidia(hookCtx) {
  const dados = hookCtx.data;
  if (!dados || typeof dados !== 'object' || !('media' in dados)) return { continue: true };
  const { media, ...resto } = dados;
  return { continue: true, data: resto };
}

class DescartaMidia {
  async onLoad(ctx) {
    ctx.registerHook('message:received', async hookCtx => semMidia(hookCtx));
    ctx.registerHook('message:sent', async hookCtx => semMidia(hookCtx));
  }
}

module.exports = DescartaMidia;
module.exports.default = DescartaMidia;
