import styles from './PatcherWindow.module.scss';

/**
 * Caucasus dusk pine silhouettes, fireflies, stars, and moonlit atmosphere.
 */
export function CaucasusBackdrop() {
  return (
    <>
      <svg
        className={styles.trees}
        viewBox="0 0 520 96"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
      >
        {/* Distant slate-pine ridge */}
        <g fill="#233038">
          <polygon points="0,96 28,38 56,96" />
          <polygon points="44,96 76,28 108,96" />
          <polygon points="96,96 128,42 160,96" />
          <polygon points="150,96 184,30 218,96" />
          <polygon points="210,96 244,44 278,96" />
          <polygon points="268,96 302,26 336,96" />
          <polygon points="324,96 358,40 392,96" />
          <polygon points="380,96 416,28 452,96" />
          <polygon points="438,96 476,36 514,96" />
        </g>
        {/* Foreground deep pine silhouettes */}
        <g fill="#19242b">
          <polygon points="0,96 20,48 40,96" />
          <polygon points="25,96 50,36 75,96" />
          <polygon points="55,96 80,52 105,96" />
          <polygon points="85,96 110,32 135,96" />
          <polygon points="110,96 135,46 160,96" />
          <polygon points="140,96 165,38 190,96" />
          <polygon points="170,96 195,50 220,96" />
          <polygon points="200,96 225,34 250,96" />
          <polygon points="235,96 260,48 285,96" />
          <polygon points="265,96 290,36 315,96" />
          <polygon points="298,96 323,52 348,96" />
          <polygon points="328,96 353,30 378,96" />
          <polygon points="355,96 380,44 405,96" />
          <polygon points="385,96 410,54 435,96" />
          <polygon points="415,96 440,34 465,96" />
          <polygon points="445,96 470,48 495,96" />
          <polygon points="475,96 502,38 525,96" />
        </g>
        {/* Subtle warm firefly specks in the foliage */}
        <g fill="#d4dab4" opacity="0.65">
          <rect x="64" y="68" width="2" height="2" />
          <rect x="122" y="76" width="1.5" height="1.5" />
          <rect x="182" y="64" width="1.5" height="1.5" />
          <rect x="342" y="72" width="2" height="2" />
          <rect x="404" y="62" width="1.5" height="1.5" />
          <rect x="462" y="74" width="2" height="2" />
        </g>
      </svg>

      <div className={styles.skyStars} aria-hidden="true" />
      <div className={styles.skyGlint} aria-hidden="true" />
      <div className={styles.skyAura} aria-hidden="true" />
    </>
  );
}
