class Animal: pass
class Cat(Animal): pass

def adopt(pet: Cat) -> Animal:
    return pet

pet: Cat = Animal()
adopt(Animal())
