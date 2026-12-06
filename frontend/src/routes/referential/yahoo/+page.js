import { instance } from "$lib/axiosAPI.js";

export async function load() {
  try {
    const response = await instance.get('/referential/assets');
    return { assets: response.data || [] };
  } catch (error) {
    console.error(error);
    // @ts-ignore
    return { assets: [], error: error.message };
  }
}
