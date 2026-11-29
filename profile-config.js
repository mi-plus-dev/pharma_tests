// false включает локальные профили в браузере.
const profileCloudEnabled = true;

const profileServer = Object.freeze(profileCloudEnabled ? {
  url: 'https://ea4cacda818b9a15d9ffbffb6c9de492.supa.tatnet.cloud',
  publishableKey: 'sb_publishable_w1CytXfkWXZl6vRLIpoAdWn5w0Ck'
} : {
  url: '',
  publishableKey: ''
});
