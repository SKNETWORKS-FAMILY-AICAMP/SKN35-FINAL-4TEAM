/** 등록한 에이전트의 자리 하나로 비교를 만드는 화면 주소. 앱 안 '시험하기' 흐름에서 연다 */
export const compareHref = (version: number, slot: number) => `/?view=test&version=${version}&slot=${slot}`;
