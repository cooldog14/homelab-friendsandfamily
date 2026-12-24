const endpoint = 'https://health.malice.biz/monitoring';

export default {
  async scheduled(_event, env) {
    const ping = new URL(env.HEARTBEAT_URL);
    if (ping.origin !== 'https://hc-ping.com' || ping.pathname === '/') {
      throw new Error('Invalid Healthchecks ping configuration');
    }
    let healthy = false;
    let probe = 'network';
    try {
      const response = await fetch(endpoint, {
        redirect: 'manual', cache: 'no-store', signal: AbortSignal.timeout(8000),
      });
      probe = response.status;
      healthy = response.status === 200 && (await response.json()).ok === true;
    } catch (error) {
      probe = error.name;
    }
    if (!healthy) ping.pathname = ping.pathname.replace(/\/$/, '') + '/fail';
    let delivery;
    try {
      const sent = await fetch(ping.href, {redirect: 'manual', signal: AbortSignal.timeout(8000)});
      delivery = sent.status;
    } catch (error) {
      // Never log a fetch exception containing the secret ping URL.
      delivery = error.name;
    }
    console.log({probe, healthy, delivery});
    if (!(delivery >= 200 && delivery < 300)) throw new Error('Healthchecks delivery failed');
  },
};
