import partyLogo from "./united-russia.svg";

// Horizontal lockup from the party's public programme site, https://np.er.ru/.
export function AtlasMark() {
  return <img className="party-logo" src={partyLogo} alt="Единая Россия" width={137} height={35} />;
}
