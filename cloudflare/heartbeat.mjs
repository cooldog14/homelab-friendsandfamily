const endpoint = 'https://health.malice.biz/monitoring';

export default {
  async scheduled(_event, env) {
    const ping = new URL(env.HEALTHCHECKS_URL);
    if (ping.origin !== 'https://hc-ping.com' || ping.pathname === '/') {
      throw new Error('Invalid Healthchecks ping configuration');
    }
    let healthy = false;
    try {
      const response = await fetch(endpoint, {
        redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(8000),
      });
      healthy = response.status === 200 && (await response.json()).ok === true;
    } catch {
      // A timeout, redirect or invalid body is not proof of health.
    }
    if (!healthy) ping.pathname = ping.pathname.replace(/\/$/, '') + '/fail';
    try {
      const sent = await fetch(ping, {redirect: 'error', signal: AbortSignal.timeout(8000)});
      if (sent.ok) return;
    } catch {
      // Never log a fetch exception containing the secret ping URL.
    }
    throw new Error('Healthchecks delivery failed');
  },
};
