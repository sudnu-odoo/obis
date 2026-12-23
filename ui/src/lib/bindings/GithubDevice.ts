/**
 * What the person needs to approve the sign-in on GitHub.
 */
export type GithubDevice = { userCode: string, verificationUri: string, expiresIn: number, deviceCode: string, interval: number, };
